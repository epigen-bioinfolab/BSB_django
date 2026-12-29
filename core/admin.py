from django.contrib import admin

import csv

from django.http import HttpResponse

from django.contrib import messages

from .membership import send_signup_code
from .models import (Award, ContactMessage, Education, Event, Experience,
                     MemberCategory, MembershipApplication, Post, Profile,
                     ProfessionalMembership, Publication, ResearchActivity,
                     SitePublication, Subscriber)


@admin.register(MemberCategory)
class MemberCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order', 'show_designation', 'is_active')
    list_editable = ('order', 'show_designation', 'is_active')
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
    list_display = ('title', 'starts_at', 'venue', 'is_published')
    list_filter = ('is_published',)
    search_fields = ('title', 'summary', 'body', 'venue')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'starts_at'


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


@admin.action(description='Approve and email the sign-up code')
def approve_applications(modeladmin, request, queryset):
    for app in queryset:
        if app.code_used:
            modeladmin.message_user(
                request, f'{app.full_name}: already has an account, skipped.', messages.WARNING)
            continue
        code = app.approve()
        if send_signup_code(app, request):
            modeladmin.message_user(
                request, f'{app.full_name}: approved. Sign-up code {code} sent to {app.email}.')
        else:
            modeladmin.message_user(
                request,
                f'{app.full_name}: approved, but the email could not be sent. '
                f'Give them this code yourself: {code}', messages.WARNING)


@admin.action(description='Resend the sign-up code email (approved, no account yet)')
def resend_code(modeladmin, request, queryset):
    for app in queryset.filter(status=MembershipApplication.APPROVED, user__isnull=True):
        ok = send_signup_code(app, request)
        modeladmin.message_user(
            request,
            f'{app.full_name}: code {app.signup_code} ' + ('emailed again.' if ok else
                                                           'could not be emailed. Send it by hand.'),
            messages.SUCCESS if ok else messages.WARNING)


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
        ('Applicant', {'fields': ('full_name', 'phone', 'email', 'profile_image')}),
        ('Current address', {'fields': ('address_line1', 'address_line2', 'city',
                                        'zip_code', 'state', 'country')}),
        ('Affiliation and education', {'fields': ('organization', 'designation',
                                                  'institution', 'degree')}),
        ('Work address', {'fields': ('work_phone', 'work_email', 'work_city',
                                     'work_zip_code', 'work_state', 'work_country')}),
        ('Payment', {'fields': ('payment_trx_id', 'payment_proof')}),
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
