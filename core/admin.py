from django.contrib import admin

from .models import (Award, Education, Experience, MemberCategory, Post, Profile,
                     ProfessionalMembership, Publication, ResearchActivity)


@admin.register(MemberCategory)
class MemberCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'order', 'is_active')
    list_editable = ('order', 'is_active')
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
