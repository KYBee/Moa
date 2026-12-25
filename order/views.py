from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from .models import *
from funding.models import *
from .forms import *
from django.core.paginator import Paginator

def order_list(request):
    # 완료 시간이 지난 주문은 구인 완료 상태로 바꾼다.
    Order.close_expired()

    sort = request.GET.get("sort", '0')
    status = request.GET.get("status", '1')
    # page = request.GET['page']

    # Query String을 통한 정렬
    if sort == '1':
        orders = Order.objects.all().order_by('target_time')
    else:
        # created_at 은 날짜만 담고 있어서 같은 날 만든 주문은 pk 로 순서를 정한다.
        orders = Order.objects.all().order_by('-created_at', '-pk')

    # Query String을 통한 미완료, 전체 주문 Filtering
    if status == '1':
        orders = orders.filter(order_status=False)

    #Pagination Code
    # paginator = Paginator(orders, PAGINATOR_COUNT)

    # if page == None:
    #     page = 1
    
    # orders = paginator.get_page(page)

    context = {
        'orders': orders,
        'sort' : sort,
        'status' : status,
        # 'page': page,
    } 

    return render(request, 'order/order_list.html', context)

def order_read(request, pk):
    if request.user.is_anonymous:
        return redirect('user:user_login')

    Order.close_expired()

    order = get_object_or_404(Order, pk=pk)
    fund = Fund.objects.filter(participant=request.user, order=order).first()

    context = {
        'order': order,
        'fund' : fund
    }

    return render(request, 'order/order_read.html', context)


def _check_order_form(form, check_time=True):
    """주문서 폼을 검사해서 (저장 전 주문, 오류 표시) 를 돌려준다."""
    error = {}

    if not form.is_valid():
        if 'target_time' in form.errors:
            error['target_time'] = True
        if 'chat_room' in form.errors:
            error['chat_room'] = True
        if not error:
            error['form_invalid'] = True
        return None, error

    order = form.save(commit=False)

    # "무관"을 체크하면 입력칸이 비활성화되어 값이 넘어오지 않는다.
    if not order.target_people:
        order.target_people = "무관"
    if not order.target_money:
        order.target_money = "무관"

    if check_time and order.target_time <= timezone.now():
        error['target_time'] = True

    # 참여자가 오픈채팅방으로 모이기 때문에 링크는 꼭 있어야 한다.
    if not order.chat_room:
        error['chat_room'] = True

    return order, error


def order_create(request):
    if request.user.is_anonymous:
        return redirect('user:user_login')

    if request.method == "POST":
        form = OrderForm(request.POST)
        order, error = _check_order_form(form)

        # 체험 사이트는 방문자 데이터를 쿠키에 담기 때문에 주문 수에 한도가 있다.
        if settings.DEMO_MODE and Order.objects.count() >= settings.DEMO_MAX_ORDERS:
            error['demo_limit'] = True

        if not error:
            order.host = request.user
            order.save()

            Fund.objects.create(
                order=order,
                participant=request.user,
            )
            return redirect('order:order_read', order.pk)

        context = {
            'form': form,
        }
        context.update(error)
        return render(request, 'order/order_create.html', context)

    else:
        form = OrderForm()
        context = {
            'form' : form,
        }
        return render(request, 'order/order_create.html', context)


def order_update(request, pk):
    if request.user.is_anonymous:
        return redirect('user:user_login')

    order = get_object_or_404(Order, pk=pk)
    if request.user != order.host:
        return redirect('order:order_read', order.pk)

    if request.method == "POST" and request.user == order.host:
        form = OrderForm(request.POST, instance=order)
        # 이미 완료된 주문은 지난 완료 시간을 그대로 둔 채 다른 내용만 고칠 수 있다.
        order, error = _check_order_form(form, check_time=not order.order_status)

        if not error:
            order.save()
            return redirect('order:order_read', order.pk)

        context = {
            'form': form,
        }
        context.update(error)
        return render(request, 'order/order_update.html', context)
    else:
        form = OrderForm(instance=order)
        context = {
            'form': form
        }
        return render(request, 'order/order_update.html', context)


def order_delete(request, pk):
    if request.user.is_anonymous:
        return redirect('user:user_login')

    order = get_object_or_404(Order, pk=pk)
    if request.user != order.host:
        return redirect('order:order_read', order.pk)

    if request.method == "POST" and request.user == order.host:
        order.delete()
        return redirect('order:order_list')
    else:
        return redirect('order:order_read', order.pk)

def order_close(request, pk):
    if request.user.is_anonymous:
        return redirect('user:user_login')

    order = get_object_or_404(Order, pk=pk)
    if request.user != order.host:
        return redirect('order:order_read', order.pk)

    if request.method == "POST" and request.user == order.host:

        order.order_status = True
        order.save()

        return redirect('order:order_read', order.pk)
    else:
        return redirect('order:order_read', order.pk)
