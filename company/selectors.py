from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from accounts.models import User
from company.models import Company


def public_companies_queryset():
    return (
        Company.objects.filter(is_active=True)
        .annotate(
            services_count=Count(
                "services",
                filter=Q(services__is_active=True),
                distinct=True,
            ),
            barbers_count=Count(
                "employees",
                filter=Q(
                    employees__role=User.Role.BARBER,
                    employees__is_active=True,
                    employees__user__is_active=True,
                ),
                distinct=True,
            ),
        )
        .order_by("name", "id")
    )


def list_public_companies(*, search: str = "", state: str = "", city: str = ""):
    queryset = public_companies_queryset()
    search = search.strip()
    state = state.strip()
    city = city.strip()

    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(slug__icontains=search)
            | Q(neighborhood__icontains=search)
        )
    if state:
        queryset = queryset.filter(state=state.upper())
    if city:
        queryset = queryset.filter(city__icontains=city)

    return queryset


def get_public_company(company_slug: str):
    return get_object_or_404(public_companies_queryset(), slug=company_slug)
