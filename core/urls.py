from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.generic import TemplateView
from . import views
from .forms import SignInForm, StyledPasswordChangeForm

app_name = 'core'


def page(route, template, name):
    return path(route, TemplateView.as_view(template_name=f'core/{template}.html'), name=name)


urlpatterns = [
    path('', views.home, name='home'),
    page('about/', 'about', 'about'),
    page('constitution/', 'constitution', 'constitution'),
    page('activities/', 'activities', 'activities'),
    page('service/', 'service', 'service'),
    page('service/detail/', 'single_service', 'single_service'),
    page('policy-and-advocacy/', 'policy-and-advocacy', 'policy_and_advocacy'),
    path('news/', views.news_list, name='news'),
    path('news/<slug:slug>/', views.news_detail, name='news_detail'),
    page('events/', 'events', 'events'),
    page('blog-sidebar/', 'blog_sidebar', 'blog_sidebar'),
    page('blog/', 'blog_single', 'blog_single'),
    page('casestudy/', 'casestudy', 'casestudy'),
    page('portfolio/', 'portfolio_gallery', 'portfolio'),
    page('project/', 'single_project', 'single_project'),
    path('members/<slug:category>/', views.members, name='members'),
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
