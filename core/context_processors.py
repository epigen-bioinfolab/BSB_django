from .models import MemberCategory


def site_menu(request):
    """Gives every page the member categories for the Members menu, so the menu
    always matches what is set up under Member categories in the admin."""
    return {'member_categories': MemberCategory.objects.filter(is_active=True)}
