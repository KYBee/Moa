from django.shortcuts import render, redirect, get_object_or_404
from .models import *
from .views import *
from .forms import *
from order.urls import *

from django.contrib.auth import authenticate
from django.contrib.auth import login
from django.contrib.auth import logout

from django.core.validators import validate_email
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.views.decorators.csrf import csrf_protect
from django.conf import settings
from django.http import Http404

from config.demo import ensure_demo_data
from config.sandbox import start_sandbox

@csrf_protect
def user_signup(request):
    if settings.DEMO_MODE:
        # 체험 사이트는 체험 계정으로만 들어온다.
        raise Http404()
    if request.user.is_authenticated:
        return redirect('order:order_list')

    if request.method == "POST":
        form = SignupForm(request.POST)

        # error handling
        error = {}

        username = request.POST['username']
        email = request.POST['email']
        password1 = request.POST['password1']
        password2 = request.POST['password2']

        try:
            request.POST['is_agree']
        except:
            error['is_agree'] = "약관에 동의하셔야 합니다."

        try:
            validate_email(email)
        except ValidationError:
            error['email'] = '올바른 이메일 형식이 아닙니다.'
        else: 
            if Participant.objects.filter(email=email).exists():
                error['email'] = '이미 존재하는 이메일 입니다.'    

        try:
            validate_password(password1)
            validate_password(password2)
        except:
            error['password'] = "영문자, 숫자, 특수문자의 조합을 사용하세요."
        else:
            if password1 != password2:
                error['password'] = "입력하신 비밀번호가 서로 다릅니다."

        if Participant.objects.filter(username=username).exists():
            error['username'] = "이미 존재하는 아이디 입니다."

        # signup
        if len(error) != 0 or not(form.is_valid()):
            context = {
                'form' : form
            }
            context.update(error)
            return render(request, 'user/user_signup.html', context)
        else:
            form.save()
            return redirect('user:user_signup_success')
    
    else:
        form = SignupForm()
        context = {
            'form' : form,
        }
        return render(request, 'user/user_signup.html', context)

@csrf_protect
def user_login(request):
    if request.user.is_authenticated:
        return redirect('order:order_list')

    if settings.DEMO_MODE:
        # 체험 사이트는 아이디·비밀번호 로그인을 받지 않는다. 체험 버튼만 보여 준다.
        context = {'form': LoginForm()}
        if request.method == "POST":
            context['error'] = "체험 사이트에서는 체험 계정으로만 들어올 수 있습니다."
        return render(request, 'user/user_login.html', context)

    if request.method == "POST":
        form = LoginForm(request.POST)
        
        email = request.POST['email']
        password = request.POST['password']
        user = authenticate(username=email, password=password)
        
        if user is not None:
            login(request, user)
            return redirect('order:order_list')
        else:
            context = {
                'form': form,
                'error': "아이디, 비밀번호를 다시 확인해주세요",
            }
            return render(request, 'user/user_login.html', context)

    else:
        form = LoginForm()
        context = {
            'form': form,
        }
        return render(request, 'user/user_login.html', context)

@csrf_protect
def user_logout(request):
    if request.method == "POST" and request.user.is_authenticated:
        logout(request)

    return redirect('order:order_list')
                

def user_signup_success(request):
    if settings.DEMO_MODE:
        raise Http404()
    if request.user.is_authenticated:
        return redirect("order:order_list")
    else:
        context = {

        }
        return render(request, 'user/user_signup_success.html', context)



@csrf_protect
def user_demo_login(request):
    """체험(샘플) 사이트: 가입 없이 체험 계정으로 로그인한다. MOA_DEMO 가 켜져 있을 때만 동작."""
    if not settings.DEMO_MODE:
        raise Http404()

    if request.method == "POST":
        # 이 브라우저(방문자)만 쓰는 DB 를 열고, 샘플 주문이 다 끝났으면 새로 채운다.
        start_sandbox(request)
        demo = ensure_demo_data()
        login(request, demo, backend='django.contrib.auth.backends.ModelBackend')
        return redirect('order:order_list')

    return redirect('user:user_login')
