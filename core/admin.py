from django.contrib import admin

import csv

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from django.contrib import messages

from .membership import FAILED, NOT_CONFIGURED, SENT, send_signup_code
from .name_import import NameImportError, clean_name, names_from_text, read_upload
from django.utils.html import format_html

from .models import Project
from .models import (InstitutionalRepresentative, MediaWingMember, OutreachWingMember,
                     EducationWingMember, MembershipWingMember, LegalWingMember)
from .models import (Activity, GalleryPhoto, Award, ContactMessage, Education, Event, Experience,
                     ExecutiveMember, FoundingMember, MemberCategory,
                     MembershipApplication, Post, Profile, ProfessionalMembership,
                     Publication, ResearchActivity, SitePublication, Subscriber)


@admin.register(MemberCategory)
class MemberCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order', 'static_group', 'show_designation', 'is_active')
    list_editable = ('order', 'static_group', 'show_designation', 'is_active')
    prepopulated_fields = {'slug': ('name',)}


@admin.action(description='Mark selected profiles as approved')
def approve(modeladmin, request, queryset):
    queryset.update(status=Profile.APPROVED)


@admin.action(description='Mark selected profiles as rejected')
def reject(modeladmin, request, queryset):
    queryset.update(status=Profile.REJECTED)


class EducationInline(admin.TabularInline):
    model = Education
    extra = 0


class ExperienceInline(admin.StackedInline):
    model = Experience
    extra = 0


class ResearchInline(admin.StackedInline):
    model = ResearchActivity
    extra = 0


class MembershipInline(admin.TabularInline):
    model = ProfessionalMembership
    extra = 0


class PublicationInline(admin.StackedInline):
    model = Publication
    extra = 0


class AwardInline(admin.TabularInline):
    model = Award
    extra = 0


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    inlines = [EducationInline, ExperienceInline, ResearchInline,
               MembershipInline, PublicationInline, AwardInline]
    readonly_fields = ('handle',)
    list_display = ('__str__', 'handle', 'user', 'category', 'status', 'institution', 'created_at')
    list_filter = ('status', 'category')
    search_fields = ('full_name', 'handle', 'user__username', 'user__email', 'institution')
    actions = [approve, reject]
    # Set Category and Status straight from the list, then press "Save" at the bottom.
    list_editable = ('category', 'status')

    def get_actions(self, request):
        """One bulk action per category: "Set category: Life Member", etc."""
        actions = super().get_actions(request)
        for cat in MemberCategory.objects.all():
            def make(cat):
                def set_category(modeladmin, request, queryset):
                    n = queryset.update(category=cat)
                    modeladmin.message_user(request, f'{n} profile(s) set to {cat.name}.')
                set_category.short_description = f'Set category: {cat.name}'
                return set_category
            func = make(cat)
            name = f'set_category_{cat.pk}'
            actions[name] = (func, name, func.short_description)
        return actions


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'published_at', 'is_published')
    list_filter = ('is_published', 'category')
    search_fields = ('title', 'summary', 'body')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'published_at'


@admin.register(SitePublication)
class SitePublicationAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'published_at', 'is_published')
    list_filter = ('category', 'is_published')
    search_fields = ('title', 'summary', 'body')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'published_at'


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'mode', 'starts_at', 'venue', 'is_published')
    list_filter = ('category', 'mode', 'is_published')
    search_fields = ('title', 'summary', 'body', 'venue')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'starts_at'
    fieldsets = (
        (None, {'fields': ('title', 'slug', 'category', 'summary', 'body', 'image')}),
        ('When and where', {'fields': ('starts_at', 'ends_at', 'mode', 'venue')}),
        ('Online meeting (Zoom, Meet, Teams)', {
            'fields': ('meeting_link', 'meeting_details', 'link_members_only')}),
        ('Registration and visibility', {'fields': ('registration_link', 'is_published')}),
    )


@admin.action(description='Mark selected messages as handled')
def mark_handled(modeladmin, request, queryset):
    queryset.update(is_handled=True)


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ('subject', 'name', 'email', 'created_at', 'is_handled')
    list_filter = ('is_handled', 'created_at')
    search_fields = ('name', 'email', 'subject', 'message')
    readonly_fields = ('name', 'email', 'subject', 'message', 'created_at')
    actions = [mark_handled]

    def has_add_permission(self, request):
        return False        # messages only arrive through the website


@admin.action(description='Download selected emails as CSV')
def export_csv(modeladmin, request, queryset):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="subscribers.csv"'
    writer = csv.writer(response)
    writer.writerow(['email', 'subscribed_at', 'is_active'])
    for sub in queryset:
        writer.writerow([sub.email, sub.subscribed_at.isoformat(), sub.is_active])
    return response


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ('email', 'subscribed_at', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('email',)
    actions = [export_csv]


def _report_code(modeladmin, request, app, verb):
    """Tell the admin what happened, and always show the code so it is never lost."""
    status, detail = send_signup_code(app, request)
    code = app.signup_code
    if status == SENT:
        modeladmin.message_user(
            request, f'{app.full_name}: {verb}. Sign-up code {code} was emailed to {app.email}.')
    elif status == NOT_CONFIGURED:
        modeladmin.message_user(
            request,
            f'{app.full_name}: {verb}, but NO EMAIL WAS SENT because email is not set up on the '
            f'server yet. Send them this code yourself (WhatsApp, SMS or your own email): {code}',
            messages.WARNING)
    else:
        modeladmin.message_user(
            request,
            f'{app.full_name}: {verb}, but the email could not be sent ({detail}). '
            f'Send them this code yourself: {code}', messages.ERROR)


@admin.action(description='Approve and email the sign-up code')
def approve_applications(modeladmin, request, queryset):
    for app in queryset:
        if app.code_used:
            modeladmin.message_user(
                request, f'{app.full_name}: already has an account, skipped.', messages.WARNING)
            continue
        app.approve()
        _report_code(modeladmin, request, app, 'approved')


@admin.action(description='Resend the sign-up code email (approved, no account yet)')
def resend_code(modeladmin, request, queryset):
    for app in queryset.filter(status=MembershipApplication.APPROVED, user__isnull=True):
        _report_code(modeladmin, request, app, 'code resent')


@admin.action(description='Reject selected applications')
def reject_applications(modeladmin, request, queryset):
    n = queryset.filter(user__isnull=True).update(status=MembershipApplication.REJECTED)
    modeladmin.message_user(request, f'{n} application(s) rejected.')


@admin.register(MembershipApplication)
class MembershipApplicationAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'email', 'membership_type', 'status', 'payment_trx_id',
                    'account_created', 'created_at')
    list_filter = ('status', 'membership_type')
    search_fields = ('full_name', 'email', 'phone', 'organization', 'payment_trx_id')
    actions = [approve_applications, resend_code, reject_applications]
    date_hierarchy = 'created_at'
    readonly_fields = ('signup_code', 'approved_at', 'user', 'created_at')
    fieldsets = (
        ('Review', {'fields': ('status', 'signup_code', 'approved_at', 'user', 'admin_note')}),
        ('Membership', {'fields': ('membership_type', 'created_at')}),
        ('Applicant', {'fields': ('full_name', 'phone', 'email')}),
        ('Current address', {'fields': ('address_line1', 'address_line2', 'city',
                                        'zip_code', 'state', 'country')}),
        ('Affiliation and education', {'fields': ('department', 'organization', 'designation',
                                                  'education_department', 'institution', 'degree')}),
        ('Work address', {'fields': ('work_phone', 'work_email', 'work_city',
                                     'work_zip_code', 'work_state', 'work_country')}),
        ('Payment', {'fields': ('payment_trx_id', 'payment_proof')}),
        ('Student ID (student applications)', {'fields': ('student_id_card',)}),
    )

    @admin.display(boolean=True, description='Account made')
    def account_created(self, obj):
        return obj.code_used

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Setting Status to Approved by hand also makes the code (you can then send it).
        if obj.status == MembershipApplication.APPROVED and not obj.signup_code:
            obj.approve()
            messages.info(request, f'Sign-up code for {obj.full_name}: {obj.signup_code} '
                                   '(use "Resend the sign-up code email" to email it).')


class _CommitteeAdmin(admin.ModelAdmin):
    """Typed-in page lines. Drag the rows (or type numbers) to set the order.
    "Import names" adds many people at once from a file or pasted list."""
    list_display = ('name', 'designation', 'account', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    list_display_links = ('name',)
    search_fields = ('name', 'designation')
    autocomplete_fields = ('user',)
    ordering = ('order', 'id')
    list_per_page = 200
    change_list_template = 'admin/core/committee_change_list.html'

    class Media:
        js = ('js/admin_reorder.js',)

    @admin.display(description='Account')
    def account(self, obj):
        return obj.user.get_username() if obj.user_id else '\u2014'

    # ---- bulk import of names
    def _import_url_name(self):
        return f'admin:{self.model._meta.app_label}_{self.model._meta.model_name}_import'

    def get_urls(self):
        info = f'{self.model._meta.app_label}_{self.model._meta.model_name}'
        return [path('import-names/', self.admin_site.admin_view(self.import_names),
                     name=f'{info}_import')] + super().get_urls()

    def _import_page(self, request, **extra):
        context = {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': 'Import names',
            'designation': request.POST.get('designation', 'NA') if request.method == 'POST' else 'NA',
            'placeholder_count': self.model.objects.filter(name__iexact='[Full Name]').count(),
            'current_count': self.model.objects.count(),
            **extra,
        }
        return TemplateResponse(request, 'admin/core/import_names.html', context)

    def import_names(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied
        if request.method != 'POST':
            return self._import_page(request, step='form')

        step = request.POST.get('step')
        if step == 'parse':
            blocks = []
            try:
                upload = request.FILES.get('file')
                if upload:
                    blocks += read_upload(upload)
                pasted = request.POST.get('pasted', '').strip()
                if pasted:
                    names = names_from_text(pasted)
                    if names:
                        blocks.append(('Pasted names', names))
                if not blocks:
                    raise NameImportError('Choose a file or paste some names first.')
            except NameImportError as exc:
                messages.error(request, str(exc))
                return self._import_page(request, step='form')
            return self._import_page(request, step='preview', blocks=[
                {'index': i, 'label': label, 'count': len(names), 'text': '\n'.join(names)}
                for i, (label, names) in enumerate(blocks)])

        if step == 'confirm':
            designation = request.POST.get('designation', '').strip()[:160]
            wanted = []
            for i in range(int(request.POST.get('count') or 0)):
                if request.POST.get(f'use_{i}'):
                    wanted += [clean_name(line)
                               for line in request.POST.get(f'names_{i}', '').splitlines()]
            wanted = [n for n in wanted if len(n) >= 2][:1000]
            with transaction.atomic():
                removed = 0
                if request.POST.get('remove_placeholders'):
                    removed = self.model.objects.filter(name__iexact='[Full Name]').delete()[0]
                existing = {n.casefold() for n in self.model.objects.values_list('name', flat=True)}
                added = skipped = 0
                for name in wanted:
                    if name.casefold() in existing:
                        skipped += 1
                        continue
                    existing.add(name.casefold())
                    self.model(name=name, designation=designation).save()
                    added += 1
            text = f'Added {added} name(s).'
            if skipped:
                text += f' {skipped} already on the list were skipped.'
            if removed:
                text += f' Removed {removed} placeholder line(s).'
            messages.success(request, text)
            return redirect(reverse(f'admin:{self.model._meta.app_label}_'
                                    f'{self.model._meta.model_name}_changelist'))
        return redirect(reverse(self._import_url_name()))


@admin.register(FoundingMember)
class FoundingMemberAdmin(_CommitteeAdmin):
    fields = ('name', 'designation', 'user', 'photo', 'order', 'is_active')


@admin.register(ExecutiveMember)
class ExecutiveMemberAdmin(_CommitteeAdmin):
    fields = ('name', 'designation', 'user', 'order', 'is_active')


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'published_at', 'is_published')
    list_filter = ('category', 'is_published')
    search_fields = ('title', 'body')
    prepopulated_fields = {'slug': ('title',)}


@admin.register(GalleryPhoto)
class GalleryPhotoAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'taken_on', 'is_published')
    list_filter = ('is_published',)


@admin.register(InstitutionalRepresentative)
class InstitutionalRepresentativeAdmin(_CommitteeAdmin):
    list_display = ('name', 'institution', 'order', 'is_active')
    search_fields = ('name', 'institution')
    fields = ('name', 'institution', 'user', 'order', 'is_active')


for _wing in (MediaWingMember, OutreachWingMember, EducationWingMember,
              MembershipWingMember, LegalWingMember):
    admin.site.register(_wing, ExecutiveMemberAdmin)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('title', 'order', 'is_published')
    list_editable = ('order', 'is_published')
    list_filter = ('is_published',)
    search_fields = ('title', 'summary', 'body')
    prepopulated_fields = {'slug': ('title',)}
    fields = ('title', 'slug', 'summary', 'body', 'current_photo', 'image',
              'order', 'is_published')
    readonly_fields = ('current_photo',)

    @admin.display(description='Photo now on the site')
    def current_photo(self, obj):
        if not obj.pk:
            return 'Upload a photo below.'
        return format_html('<img src="{}" alt="" style="max-width:320px">', obj.image_url)
