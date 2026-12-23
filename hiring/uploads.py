"""Sequential, owner-scoped chunks on a private staging volume."""

import hashlib
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from .forms import Demo
from .models import Teacher
from .services import log, require, role

CHUNK = 1024 * 1024


@login_required
@require_POST
@transaction.atomic
def upload(request):
    require(role(request.user, "Teacher"))
    teacher = get_object_or_404(Teacher.objects.select_for_update(), user=request.user)
    folder = Path(settings.MEDIA_ROOT) / "staging"
    folder.mkdir(exist_ok=True, parents=True)
    params = request.POST
    try:
        size = int(params["size"])
        offset = int(params["offset"])
    except ValueError, KeyError:
        return JsonResponse({"error": "Invalid size."}, status=400)
    require(0 < size <= 100 * CHUNK and len(params["key"]) <= 300)
    key = hashlib.sha256(f"{params['key']}:{size}".encode()).hexdigest()
    path = folder / f"{teacher.pk}-{key}"
    current = path.stat().st_size if path.exists() else 0
    if offset != current:
        return JsonResponse({"offset": current})
    if current < size:
        part = request.FILES.get("chunk")
        require(part and 0 < part.size <= min(CHUNK, size - current))
        for stale in folder.glob(f"{teacher.pk}-*"):
            if stale != path:
                stale.unlink(missing_ok=True)
        with path.open("ab") as out:
            for block in part.chunks():
                out.write(block)
        return JsonResponse({"offset": path.stat().st_size})
    with path.open("rb") as src:
        video = UploadedFile(src, name=params["filename"], size=size)
        form = Demo(params, {"video": video})
        if not form.is_valid():
            return JsonResponse(
                {
                    "error": " ".join(
                        str(e) for errors in form.errors.values() for e in errors
                    )
                },
                status=400,
            )
        form.instance.teacher = teacher
        form.save()
        log(request.user, "Uploaded demo", form.instance)
    transaction.on_commit(lambda: path.unlink(missing_ok=True))
    return JsonResponse({"done": True})
