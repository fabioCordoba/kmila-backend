"""
URL configuration for kmila project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path
from drf_yasg.views import get_schema_view
from django.conf.urls.static import static
from drf_yasg import openapi
from rest_framework import authentication, permissions
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.core.media import protected_media
from kmila import settings

schema_view = get_schema_view(
    openapi.Info(
        title="kmila API Rest",
        default_version="v1",
        description="Documentacion kmila Api Rest",
        terms_of_service="",
        contact=openapi.Contact(email="contact@snippets.local"),
        license=openapi.License(name="BSD License"),
    ),
    # API docs are only visible to staff. Log in at /admin/ first: the session
    # cookie authenticates the Swagger/Redoc pages.
    public=False,
    permission_classes=(permissions.IsAdminUser,),
    authentication_classes=(
        authentication.SessionAuthentication,
        JWTAuthentication,
    ),
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "docs/",
        schema_view.with_ui("swagger", cache_timeout=0),
        name="schema-swagger-ui",
    ),
    path("redocs/", schema_view.with_ui("redoc", cache_timeout=0), name="schema-redoc"),
    # Signed, expiring URLs for receipts and profile pictures (no public /media/).
    path("api/media/<str:token>/", protected_media, name="protected-media"),
    path("api/", include("apps.users.api.router")),
    path("api/", include("apps.wallet.api.router")),
    path("api/", include("apps.loan.api.router")),
    path("api/", include("apps.payment.api.router")),
]

if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
