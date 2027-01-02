from decimal import Decimal

from django.utils.crypto import get_random_string

from accounts.models import User
from company.models import Company, CompanyEmployee
from services.models import Service


class FakeData:
    def email(self):
        return f"{get_random_string(10).lower()}@example.com"

    def password(self):
        return "StrongPass123!"

    def user(self, full_name=None, email=None):
        value = get_random_string(8)
        return User.objects.create_user(
            email=email or self.email(),
            full_name=full_name or f"Pessoa {value}",
            password=self.password(),
        )

    def company(self, **kwargs):
        value = get_random_string(8).lower()
        defaults = {
            "name": f"Barbearia {value}",
            "slug": f"barbearia-{value}",
        }
        defaults.update(kwargs)
        return Company.objects.create(**defaults)

    def owner(self, company):
        user = self.user()
        CompanyEmployee.objects.create(
            user=user,
            company=company,
            role=User.Role.OWNER,
            is_active=True,
        )
        return user

    def barber(self, company, is_active=True, user_is_active=True):
        user = self.user()
        if not user_is_active:
            user.is_active = False
            user.save(update_fields=["is_active"])
        return CompanyEmployee.objects.create(
            user=user,
            company=company,
            role=User.Role.BARBER,
            is_active=is_active,
        )

    def service(self, company, **kwargs):
        value = get_random_string(8)
        defaults = {
            "company": company,
            "name": f"Servico {value}",
            "price": Decimal("50.00"),
            "duration_minutes": 30,
            "is_active": True,
        }
        defaults.update(kwargs)
        return Service.objects.create(**defaults)
