from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.mail import send_mail
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from .forms import LoginForm
from .models import User
from mozilla_django_oidc.views import OIDCAuthenticationCallbackView


class CustomOIDCCallbackView(OIDCAuthenticationCallbackView):

    def login_failure(self):
        messages.error(
            self.request,
            'Login gagal. Akun Anda tidak ditemukan dalam sistem. '
        )
        return redirect('accounts:login')

# login
def login_view(request):
    return render(request, "accounts/login.html") # ke template halaman login

# logout
def logout_view(request):
    logout(request)
    return redirect("accounts:login") # ke halaman login

@login_required
def search_users(request):
    from django.http import JsonResponse
    from django.db.models import Q
    query = request.GET.get('q', '').strip()
    if not query:
        return JsonResponse({'users': []})
        
    User = get_user_model()
    users = User.objects.filter(
        Q(username__icontains=query) | 
        Q(first_name__icontains=query) | 
        Q(last_name__icontains=query)
    ).exclude(id=request.user.id)[:10]
    
    data = []
    for u in users:
        data.append({
            'username': u.username,
            'name': u.get_full_name() or u.username,
        })
    return JsonResponse({'users': data})
