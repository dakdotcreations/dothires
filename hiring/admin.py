from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django import forms
from django.contrib import admin
from django.contrib.auth.models import Group
from django.utils import timezone
from django.utils.html import format_html

from . import models as m
from . import services as s

admin.site.site_header = "Dothires operations"
for sensitive in (Authenticator, EmailAddress):
    if admin.site.is_registered(sensitive):
        admin.site.unregister(sensitive)


class Restricted(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnly(Restricted):
    def has_change_permission(self, request, obj=None):
        return False


class Roles(admin.TabularInline):
    model = m.Membership
    extra = 1


class AccountForm(forms.ModelForm):
    email = forms.EmailField()

    def clean_email(self):
        return self.cleaned_data["email"].lower()


@admin.register(m.User)
class Accounts(admin.ModelAdmin):
    form = AccountForm
    list_display = [
        "__str__",
        "is_active",
        "is_staff",
        "deletion_requested",
        "created_at",
    ]
    list_filter = ["is_active", "is_staff", "deletion_requested"]
    search_fields = ["email", "first_name", "last_name"]
    fields = [
        "email",
        "is_active",
        "is_staff",
        "groups",
        "deletion_requested",
        "consent_at",
        "last_login",
    ]
    inlines = [Roles]

    def get_readonly_fields(self, request, obj=None):
        return ["consent_at", "last_login", "deletion_requested"] + (
            ["email"] if obj else []
        )

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        if not change:
            obj.set_unusable_password()
        super().save_model(request, obj, form, change)


@admin.register(m.School)
class Schools(Restricted):
    list_display = [
        "name",
        "district",
        "ownership",
        "licence",
        "status",
        "registration",
    ]
    list_filter = ["status", "ownership"]
    search_fields = ["name", "district"]
    exclude = ["proof", "logo"]
    readonly_fields = ["registration", "verified_at", "user"]

    def registration(self, obj):
        return format_html('<a href="/files/proof/{}/">Review registration</a>', obj.pk)

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data:
            obj.verified_at = timezone.now() if obj.status == "Verified" else None
            s.notify(obj.user, "School verification · " + obj.status)
            s.log(request.user, obj.status, obj)
        super().save_model(request, obj, form, change)


@admin.register(m.Teacher)
class Teachers(ReadOnly):
    exclude = ["photo"]
    list_display = ["name", "primary_subject", "district", "completeness", "tier"]
    search_fields = ["name", "district", "primary_subject", "registration"]


class Decision(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if data.get("status") in ["Rejected", "Re-upload"] and not data.get("reason"):
            self.add_error("reason", "Explain what should change.")
        return data


@admin.register(m.Document)
class Documents(Restricted):
    form = Decision
    fields = [
        "teacher",
        "profile",
        "evidence",
        "status",
        "reason",
        "reviewed_by",
        "reviewed_at",
    ]
    readonly_fields = ["teacher", "profile", "evidence", "reviewed_by", "reviewed_at"]
    list_display = ["teacher", "kind", "status", "evidence", "reviewed_at"]
    list_filter = ["status", "kind"]

    def profile(self, obj):
        t = obj.teacher
        return format_html(
            "{} · {} · {} · {} · {}",
            t.name,
            t.birth_date,
            t.registration,
            t.education,
            t.qualifications,
        )

    def evidence(self, obj):
        return format_html(
            '<a href="/files/document/{}/">Open {}</a>', obj.pk, obj.kind
        )

    def save_model(self, request, obj, form, change):
        obj.reviewed_by = request.user
        obj.reviewed_at = timezone.now()
        obj.save()
        s.credentials(obj.teacher, request.user)
        s.log(request.user, obj.status, obj)
        s.notify(obj.teacher.user, f"{obj.kind} · {obj.status}. {obj.reason}")


@admin.register(m.Vacancy)
class Jobs(Restricted):
    list_display = ["title", "school", "district", "status", "deadline", "match"]
    list_filter = ["status", "level"]
    readonly_fields = ["school"]

    def match(self, obj):
        return format_html(
            '<a href="/jobs/{}/teachers/">Recommend teachers</a>', obj.pk
        )


class Pipeline(ReadOnly):
    list_display = ["teacher", "vacancy", "source", "status"]
    list_filter = ["status", "source"]


admin.site.register(m.Application, Pipeline)


class Payment(forms.ModelForm):
    def clean(self):
        data = super().clean()
        if data.get("status") != "Due" and not data.get("reference"):
            self.add_error("reference", "Enter the payment or credit reference.")
        return data


@admin.register(m.Invoice)
class Billing(Restricted):
    form = Payment
    list_display = ["hire", "amount", "status", "reference", "paid_at"]
    list_filter = ["status"]
    readonly_fields = ["hire", "amount", "paid_at"]

    def save_model(self, request, obj, form, change):
        if obj.status == "Paid" and not obj.paid_at:
            obj.paid_at = timezone.now()
        obj.save()
        s.log(request.user, obj.status, obj)


class Assigned(forms.ModelForm):
    def clean(self):
        data = super().clean()
        reviewer = data.get("reviewer")
        demo = data.get("demo")
        if reviewer:
            if demo and (
                demo.score != None
                or demo.review_set.exclude(pk=self.instance.pk).count()
                >= (3 if demo.needs_third else 2)
            ):
                raise forms.ValidationError("Panel complete.")
            if reviewer == (demo or self.instance).teacher.user:
                raise forms.ValidationError("Teachers cannot review themselves.")
        return data


class Assignment(admin.ModelAdmin):
    form = Assigned

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "reviewer":
            kwargs["queryset"] = m.User.objects.filter(
                is_active=True, membership__role="Reviewer"
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(m.Review)
class Reviews(Assignment):
    list_display = ["demo", "reviewer", "submitted", "pay_due"]
    readonly_fields = ["scores", "comment", "submitted"]

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (
            ["demo", "reviewer"] if obj and obj.submitted else []
        )

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.submitted) and super().has_delete_permission(
            request, obj
        )


@admin.register(m.Attempt)
class Attempts(Assignment, Restricted):
    list_display = ["exam", "teacher", "reviewer", "submitted", "score"]
    readonly_fields = [
        "exam",
        "teacher",
        "answers",
        "questions",
        "score",
        "flags",
        "submitted",
        "marks",
        "started",
        "due",
    ]


@admin.register(m.Demo)
class Demos(ReadOnly):
    list_display = [
        "topic",
        "teacher",
        "score",
        "needs_third",
        "live_slot",
        "submitted",
    ]
    exclude = ["video"]


@admin.register(m.Question)
class Questions(admin.ModelAdmin):
    list_display = ["prompt", "exam", "active", "accuracy"]
    list_filter = ["exam", "active"]

    def accuracy(self, obj):
        marks = [
            a.marks[str(i)]
            for a in obj.exam.attempt_set.exclude(score=None)
            for i, q in enumerate(a.questions)
            if q["id"] == obj.pk
        ]
        return f"{sum(marks) / len(marks):.0f}% ({len(marks)})" if marks else "—"


@admin.register(m.Hire)
class Placements(ReadOnly):
    list_display = ["application", "start", "confirmed", "guarantee_until", "salary"]


@admin.register(m.Reference)
class Referees(ReadOnly):
    list_display = ["name", "teacher", "received", "recommend"]
    exclude = ["token"]


@admin.register(m.Report)
class Reports(Restricted):
    list_display = ["actor", "application", "blocked", "resolved"]
    readonly_fields = ["actor", "application", "reason"]


@admin.register(m.Audit)
class History(ReadOnly):
    list_display = ["created", "actor", "event", "target"]
    search_fields = ["event", "target"]


admin.site.register(m.Exam)
admin.site.register(m.Badge, ReadOnly)

# A group editor can otherwise assign new privileges to their own group.
admin.site.unregister(Group)


@admin.register(Group)
class Groups(admin.ModelAdmin):
    filter_horizontal = ("permissions",)
    search_fields = ["name"]

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
