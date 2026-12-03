from rest_framework import status
from rest_framework.exceptions import ValidationError
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from rest_framework.views import APIView
from rest_framework import viewsets, mixins
from rest_framework.response import Response
from django.conf import settings
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework import generics

from apps.core.permissions.permissions import IsAdminOrReadOnly, IsSuperOrReadOnly
from apps.core.utils.send_mail import send_email
from apps.users.models import User
from apps.users.serializers.user_loan_serializers import LoanUserSerializer
from apps.users.serializers.user_serializers import (
    CustomTokenObtainPairSerializer,
    UserRegisterSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


def _set_refresh_cookie(response, refresh):
    cookie = settings.REFRESH_COOKIE
    response.set_cookie(
        cookie["key"],
        str(refresh),
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=cookie["path"],
        httponly=cookie["httponly"],
        secure=cookie["secure"],
        samesite=cookie["samesite"],
    )


def _delete_refresh_cookie(response):
    cookie = settings.REFRESH_COOKIE
    response.delete_cookie(cookie["key"], path=cookie["path"], samesite=cookie["samesite"])


def _refresh_from_request(request):
    # Cookie first; the JSON body is accepted for older clients.
    return request.COOKIES.get(settings.REFRESH_COOKIE["key"]) or request.data.get(
        "refresh"
    )


class RegisterView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    @swagger_auto_schema(
        operation_summary="Register user information",
        operation_description="It takes a set of data that defines a user and creates a record in the system database, users whose role is student or teacher can register.",
        request_body=UserRegisterSerializer,
        responses={
            201: openapi.Response(
                "Usuario creado exitosamente", UserRegisterSerializer
            ),
            400: "Error en la solicitud. Verifica los datos.",
        },
    )
    def post(self, request):
        if not settings.ALLOW_PUBLIC_REGISTRATION:
            return Response(
                {"detail": "El registro público está deshabilitado."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = UserRegisterSerializer(data=request.data)

        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class UserView(APIView):
    permission_classes = [IsAuthenticated, IsSuperOrReadOnly, IsAdminOrReadOnly]

    @swagger_auto_schema(
        operation_summary="Obtain authenticated user information",
        operation_description="Returns the authenticated user information using the JWT token in the header.",
        responses={200: UserSerializer},
    )
    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)

    @swagger_auto_schema(
        operation_summary="Update authenticated user data",
        operation_description="It receives the user's information and updates it. A JWT must be sent in the header.",
        request_body=UserUpdateSerializer,
        responses={
            200: openapi.Response("User successfully updated", UserUpdateSerializer),
            400: "Error in the request. Please check the data you have submitted.",
        },
    )
    def put(self, request):
        user = User.objects.get(id=request.user.id)
        serializer = UserUpdateSerializer(user, request.data)
        if serializer.is_valid(raise_exception=True):
            serializer.save()
            return Response(serializer.data)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class SendEmailTest(APIView):
    permission_classes = [IsAuthenticated, IsSuperOrReadOnly, IsAdminOrReadOnly]

    def get(self, request):
        user = request.user
        # Enviar correo al cliente
        subject = "Actualización de tu préstamo TEST"
        message = (
            f"Hola {user.first_name},\n\n"
            f"Se ha aplicado un interés mensual de ${0:,.2f} "
            f"a tu préstamo con codigo XXX.\n\n"
            f"Tu nuevo saldo de intereses es: ${0:,.2f}.\n"
            f"Tu saldo de capital es: ${0:,.2f}.\n\n"
            "Por favor mantente al día con tus pagos."
        )
        recipient = user.email
        try:
            # response = send_email(recipient, subject, message)
            response = send_email(
                recipient,
                subject,
                message,
            )
            print(response)
            print(f"Correo enviado a {user.email}")
        except Exception as e:
            print(f"Error enviando correo a {user.email}: {e}")
        return Response("Send Email Test")


class UserViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    API endpoint to list, view, update, and delete users.
    """

    permission_classes = [IsAuthenticated, IsSuperOrReadOnly, IsAdminOrReadOnly]
    queryset = User.objects.filter(rol="guest")
    serializer_class = LoanUserSerializer

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        user.is_active = False
        user.save(update_fields=["is_active"])
        return Response(
            {"detail": f"El usuario {user.username} ha sido desactivado."},
            status=status.HTTP_200_OK,
        )


class CustomTokenObtainPairView(TokenObtainPairView):
    """Login. Returns {user, access}; the refresh token goes in an httpOnly cookie."""

    serializer_class = CustomTokenObtainPairSerializer
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK:
            refresh = response.data.pop("refresh", None)
            if refresh:
                _set_refresh_cookie(response, refresh)
        return response


class CookieTokenRefreshView(APIView):
    """Rotates the refresh cookie and returns a new access token."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "refresh"

    def post(self, request):
        refresh = _refresh_from_request(request)
        serializer = TokenRefreshSerializer(data={"refresh": refresh})
        try:
            if not refresh:
                raise InvalidToken("No hay una sesión activa.")
            serializer.is_valid(raise_exception=True)
        except (TokenError, InvalidToken, ValidationError, User.DoesNotExist):
            # User.DoesNotExist: the account was deleted while its session was open.
            response = Response(
                {"detail": "La sesión expiró o no es válida."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
            _delete_refresh_cookie(response)
            return response

        data = dict(serializer.validated_data)
        rotated = data.pop("refresh", None)
        response = Response(data, status=status.HTTP_200_OK)
        if rotated:
            _set_refresh_cookie(response, rotated)
        return response


class LogoutView(APIView):
    """Blacklists the refresh token and clears the cookie. Always succeeds, so an
    expired access token can never keep the browser logged in."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        refresh = _refresh_from_request(request)
        if refresh:
            try:
                RefreshToken(refresh).blacklist()
            except TokenError:
                pass  # already expired or blacklisted
        response = Response(status=status.HTTP_205_RESET_CONTENT)
        _delete_refresh_cookie(response)
        return response


class CheckTokenView(APIView):
    """Returns the authenticated user. It never issues tokens: new access
    tokens only come from the refresh endpoint, so logout really ends the
    session."""

    permission_classes = [IsAuthenticated, IsSuperOrReadOnly, IsAdminOrReadOnly]

    def get(self, request):
        return Response({"user": UserSerializer(request.user).data}, status=200)


class UserSearchView(generics.ListAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsSuperOrReadOnly, IsAdminOrReadOnly]

    def get_queryset(self):
        queryset = User.objects.filter(rol="guest")
        field = self.request.query_params.get("field")
        value = self.request.query_params.get("value")

        allowed_fields = ["username", "email", "first_name", "last_name", "created_at"]

        if field in allowed_fields and value:
            lookup = {f"{field}__icontains": value}
            queryset = queryset.filter(**lookup)

        return queryset
