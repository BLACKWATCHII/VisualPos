from django.urls import path

from . import views

urlpatterns = [
    path('', views.cc_list, name='cc_list'),
    path('nueva/', views.cc_create, name='cc_create'),
    path('<int:cc_id>/editar/', views.cc_edit, name='cc_edit'),
    path('<int:cc_id>/ver/', views.cc_preview, name='cc_preview'),
    path('<int:cc_id>/pdf/', views.cc_pdf, name='cc_pdf'),
    path('<int:cc_id>/pagada/', views.cc_mark_paid, name='cc_mark_paid'),
    path('<int:cc_id>/anular/', views.cc_cancel, name='cc_cancel'),
]
