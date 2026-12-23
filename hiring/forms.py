import hashlib
import subprocess
import zipfile
from pathlib import Path

import clamd
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from . import models as m
from .identity import normalize
from .services import RUBRIC, check


def inspect(file, kind):
    suffix = Path(file.name).suffix.lower()
    check(
        file.size <= (100 if kind == "video" else 8) * 1024**2,
        "File exceeds the size limit.",
    )
    head = file.read(16)
    file.seek(0)
    if kind == "video":
        check(
            (suffix == ".mp4" and head[4:8] == b"ftyp")
            or (suffix == ".webm" and head.startswith(bytes.fromhex("1a45dfa3"))),
            "Use MP4 or WebM.",
        )
    elif kind in ("photo", "logo"):
        check(suffix in (".jpg", ".jpeg", ".png", ".webp"), "Use JPEG, PNG or WebP.")
    else:
        valid = suffix == ".pdf" and head.startswith(b"%PDF-")
        if suffix == ".docx" and zipfile.is_zipfile(file):
            with zipfile.ZipFile(file) as z:
                valid = "word/document.xml" in z.namelist()
        check(valid, "Upload a PDF or DOCX up to 8 MB.")
    file.seek(0)
    if settings.SCAN_UPLOADS:
        try:
            if settings.CLAMD_HOST:
                scan = clamd.ClamdNetworkSocket(
                    host=settings.CLAMD_HOST, timeout=90
                ).instream(file)
                check(
                    scan and scan.get("stream", ("ERROR",))[0] == "OK",
                    "Scanner did not approve this file.",
                )
            else:
                subprocess.run(
                    ["clamscan", "-"],
                    input=file.read(),
                    timeout=90,
                    check=True,
                    capture_output=True,
                )
        except OSError, subprocess.SubprocessError, clamd.ClamdError:
            raise ValidationError("Upload could not be cleared by the malware scanner.")
    file.seek(0)


class Base(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.DateTimeField):
                field.widget = forms.DateTimeInput(
                    format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
                )
            elif isinstance(field, forms.DateField):
                field.widget = forms.DateInput(
                    format="%Y-%m-%d", attrs={"type": "date"}
                )
            if isinstance(field, forms.FileField):
                field.widget = forms.FileInput()

    def clean(self):
        data = super().clean()
        for k, value in data.items():
            if isinstance(value, UploadedFile):
                inspect(value, k)
        check(
            (data.get("salary_max") or 0) >= (data.get("salary_min") or 0),
            "Check your salary range.",
        )
        return data


class Profile(Base):
    levels = forms.MultipleChoiceField(
        choices=m.options(*m.LEVELS), widget=forms.CheckboxSelectMultiple
    )
    contracts = forms.MultipleChoiceField(
        choices=m.options(*m.CONTRACTS), widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = m.Teacher
        exclude = ["user"]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        for k in ["levels", "contracts"]:
            self.initial[k] = getattr(self.instance, k).split(",")

    def clean_levels(self):
        return ",".join(self.cleaned_data["levels"])

    def clean_contracts(self):
        return ",".join(self.cleaned_data["contracts"])


class School(Base):
    class Meta:
        model = m.School
        exclude = ["user", "status", "verified_at"]


class Job(Base):
    class Meta:
        model = m.Vacancy
        exclude = ["school"]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.fields["status"].choices = m.options("Draft", "Open", "Paused", "Closed")

    def clean(self):
        d = super().clean()
        if d.get("status") == "Open" and d.get("deadline"):
            check(d["deadline"] >= timezone.localdate(), "Choose a current deadline.")
        return d


class Referee(Base):
    class Meta:
        model = m.Reference
        fields = ["name", "relationship", "contact"]
        widgets = {"contact": forms.EmailInput()}
        labels = {"contact": "Referee email address"}

    def clean_contact(self):
        return normalize(self.cleaned_data["contact"])


class Reply(Base):
    recommend = forms.TypedChoiceField(
        choices=[("yes", "Yes"), ("no", "No")],
        coerce=lambda x: x == "yes",
        label="Would you recommend this teacher?",
    )
    comment = forms.CharField(
        widget=forms.Textarea,
        label="How long have you known them, and how would you describe their teaching and conduct?",
    )

    class Meta:
        model = m.Reference
        fields = ["recommend", "comment"]


class Document(Base):
    class Meta:
        model = m.Document
        fields = ["kind", "file"]

    def clean_file(self):
        f = self.cleaned_data["file"]
        self.instance.digest = hashlib.sha256(f.read()).hexdigest()
        f.seek(0)
        check(
            not m.Document.objects.filter(digest=self.instance.digest)
            .exclude(pk=self.instance.pk)
            .exists(),
            "This file has already been submitted.",
        )
        return f


class Demo(Base):
    class Meta:
        model = m.Demo
        fields = ["topic", "video", "live_slot"]

    def clean(self):
        d = super().clean()
        check(
            bool(d.get("video")) != bool(d.get("live_slot")),
            "Choose a video or propose a live session.",
        )
        return d


class Rubric(forms.Form):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        for k in RUBRIC:
            self.fields[k] = forms.IntegerField(min_value=1, max_value=5)
        self.fields["comment"] = forms.CharField(widget=forms.Textarea)


class Chat(Base):
    class Meta:
        model = m.Message
        fields = ["body", "attachment"]


class Interview(Base):
    class Meta:
        model = m.Interview
        fields = ["method", "location", "slot"]

    def clean_slot(self):
        value = self.cleaned_data["slot"]
        check(value > timezone.now(), "Choose a future time.")
        return value


class Offer(Base):
    class Meta:
        model = m.Hire
        fields = ["start", "salary"]
