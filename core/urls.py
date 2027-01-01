from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path, register_converter
from django.views.generic import TemplateView
from . import views
from .forms import SignInForm, StyledPasswordChangeForm
from .models import Event

app_name = 'core'


class EventCategoryConverter:
    """Matches only the event categories (seminar, workshop, ...), so
    /events/seminar/ is the Seminars list and /events/agm-2027/ is one event."""
    regex = '|'.join(slug for slug, _ in Event.CATEGORY_CHOICES)

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(EventCategoryConverter, 'evcat')


def page(route, template, name):
    return path(route, TemplateView.as_view(template_name=f'core/{template}.html'), name=name)


urlpatterns = [
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    page('constitution/', 'constitution', 'constitution'),
    path('activities/', views.activities, name='activities'),
    path('activities/project/<slug:slug>/', views.project_detail, name='project_detail'),
    path('activities/item/<slug:slug>/', views.activity_detail, name='activity_detail'),
    path('activities/<slug:category>/', views.activity_list, name='activity'),
    path('gallery/', views.gallery, name='gallery'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('reset-password/', views.reset_password, name='reset_password'),
    page('service/', 'service', 'service'),
    page('service/detail/', 'single_service', 'single_service'),
    page('policy-and-advocacy/', 'policy-and-advocacy', 'policy_and_advocacy'),
    path('news/', views.news_list, name='news'),
    path('news/<slug:slug>/', views.news_detail, name='news_detail'),
    path('events/', views.event_list, name='events'),
    path('events/<evcat:category>/', views.event_list, name='event_category'),
    path('events/<slug:slug>/', views.event_detail, name='event_detail'),
    path('publications/', views.publication_list, name='publications'),
    path('publications/item/<slug:slug>/', views.publication_detail, name='publication_detail'),
    path('publications/<slug:category>/', views.publication_list, name='publication_category'),
    path('subscribe/', views.subscribe, name='subscribe'),
    page('blog-sidebar/', 'blog_sidebar', 'blog_sidebar'),
    page('blog/', 'blog_single', 'blog_single'),
    page('casestudy/', 'casestudy', 'casestudy'),
    page('portfolio/', 'portfolio_gallery', 'portfolio'),
    page('project/', 'single_project', 'single_project'),
    path('members/<slug:category>/', views.members, name='members'),
    path('apply/', views.apply, name='apply'),
    path('apply/captcha.png', views.apply_captcha, name='apply_captcha'),
    page('apply/received/', 'apply_done', 'apply_done'),
    page('pricing/', 'pricing', 'pricing'),
    page('faq/', 'faq', 'faq'),
    page('thank-you/', 'thank-you', 'thank_you'),
    path('contact/', views.contact, name='contact'),
    path('signin/', LoginView.as_view(template_name='core/signin.html',
                                      authentication_form=SignInForm,
                                      redirect_authenticated_user=True), name='signin'),
    path('signup/', views.signup, name='signup'),
    path('signout/', LogoutView.as_view(), name='signout'),
    path('profile/<int:pk>/', views.profile_by_id, name='profile_by_id'),
    path('profile/<slug:handle>/', views.profile_detail, name='profile'),
    path('account/profile/', views.my_profile, name='my_profile'),
    path('account/profile/edit/', views.profile_edit, name='profile_edit'),
    path('account/settings/', views.account_settings, name='settings'),
    path('account/password/',
         views.PasswordChange.as_view(template_name='core/password_change.html',
                                      form_class=StyledPasswordChangeForm),
         name='password_change'),
]
