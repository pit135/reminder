from mozilla_django_oidc.auth import OIDCAuthenticationBackend
from accounts.models import User

class MyOIDCABackend(OIDCAuthenticationBackend):
    def create_user(self, claims):
        email = claims.get('email')
        first_name = claims.get('given_name', '')
        last_name = claims.get('family_name', '')
        
        user = User.objects.create_user(
            email=email,
            username=email,
        )
        user.first_name = first_name
        user.last_name = last_name
        
        roles = claims.get('roles', [])
        if 'admin' in roles:
            user.is_staff = True
            user.is_superuser = True
            user.role = User.Role.ADMIN
        elif 'staff' in roles:
            user.is_staff = True
            user.role = User.Role.STAFF
            
        user.save()
        return user

    def update_user(self, user, claims):
        user.first_name = claims.get('given_name', user.first_name)
        user.last_name = claims.get('family_name', user.last_name)
        roles = claims.get('roles', [])
        if 'admin' in roles:
            user.is_staff = True
            user.is_superuser = True
            user.role = User.Role.ADMIN
        elif 'staff' in roles:
            user.is_staff = True
            user.is_superuser = False
            user.role = User.Role.STAFF
        user.save()
        return user

    def filter_users_by_claims(self, claims):
        email = claims.get('email')
        if not email:
            return self.UserModel.objects.none()
        return self.UserModel.objects.filter(email__iexact=email)