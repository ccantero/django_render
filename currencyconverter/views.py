from django.shortcuts import render
from django.http import HttpResponse, JsonResponse
from django.template.defaultfilters import floatformat
from django.utils import timezone
from django.views import generic

from currencyconverter.models import Currency,ExchangeRate
from django_render.version import BUENOS_AIRES
from currencyconverter.forms import UVAForm
from currencyconverter.serializers import CurrencySerializer,ExchangeRateSerializer, CurrencyDetailSerializer

from rest_framework import viewsets
from rest_framework import permissions


def pwa_manifest(request):
    return JsonResponse({
        "name": "Calculadora UVA",
        "short_name": "UVA",
        "description": "Calculadora UVA y cotizaciones de monedas.",
        "start_url": "/currencyconverter/calculadora_uva/",
        "scope": "/currencyconverter/",
        "display": "standalone",
        "background_color": "#000000",
        "theme_color": "#343a40",
        "icons": [
            {
                "src": "/static/currencyconverter/icons/app-icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/static/currencyconverter/icons/app-icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
        ],
    }, content_type="application/manifest+json")


def pwa_service_worker(request):
    script = """const CACHE = 'calculadora-uva-v3';
const PUBLIC_PAGES = [
  '/currencyconverter/calculadora_uva/',
  '/currencyconverter/exchangerates/'
];

function precache(cache, path) {
  return fetch(new Request(path, {cache: 'no-store'})).then(response => {
    if (response.ok) return cache.put(path, response);
  });
}

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => Promise.all(PUBLIC_PAGES.map(path => precache(cache, path)))));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || event.request.method !== 'GET') return;
  if (url.pathname === '/version/' || url.pathname.endsWith('/service-worker.js')) {
    event.respondWith(fetch(event.request, {cache: 'no-store'}));
    return;
  }
  const isNavigation = event.request.mode === 'navigate';
  event.respondWith(
    fetch(event.request, isNavigation ? {cache: 'no-store'} : undefined).then(response => {
      const cacheable = response.ok
        && url.pathname.startsWith('/currencyconverter/')
        && !url.pathname.endsWith('/service-worker.js');
      if (cacheable) {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put(event.request, copy));
      }
      return response;
    }).catch(() => caches.match(event.request))
  );
});
"""
    return HttpResponse(script, content_type="application/javascript")

UNAVAILABLE = "no disponible"
RATE_SOURCES = {
    "ARS_UVA": "Banco Ciudad",
    "USD_OFFICIAL": "dolarapi.com",
    "USD_BLUE": "dolarapi.com",
}


def _load_rate(key):
    matches = list(ExchangeRate.objects.filter(key__iexact=key)[:2])
    if len(matches) != 1:
        return None
    return matches[0]


def _usable_quote(rate):
    if rate is None or rate.last_quote is None:
        return None
    quote = rate.last_quote
    if not quote > 0:
        return None
    return quote


def _format_es_ar_number(value):
    formatted = floatformat(value, 2)
    if not formatted:
        return None
    text = str(formatted)
    negative = text.startswith("-")
    body = text[1:] if negative else text
    if "." not in body:
        whole, frac = body, "00"
    else:
        whole, frac = body.split(".", 1)
    frac = (frac + "00")[:2]
    groups = []
    remaining = whole
    while remaining:
        groups.append(remaining[-3:])
        remaining = remaining[:-3]
    grouped = ".".join(reversed(groups))
    sign = "-" if negative else ""
    return f"{sign}{grouped},{frac}"


def _format_ars(value):
    number = _format_es_ar_number(value)
    if number is None:
        return UNAVAILABLE
    return f"$ {number}"


def _format_usd(value):
    number = _format_es_ar_number(value)
    if number is None:
        return UNAVAILABLE
    return f"US$ {number}"


def _buenos_aires_date(value):
    if value is None:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.utc)
    return value.astimezone(BUENOS_AIRES).strftime("%d/%m/%Y")


def _rate_presentation(rate, source):
    quote = _usable_quote(rate)
    if quote is None:
        return {"available": False, "value": UNAVAILABLE, "date": "", "source": ""}
    return {
        "available": True,
        "value": _format_ars(quote),
        "date": _buenos_aires_date(rate.last_update),
        "source": source,
    }


def _parse_amount(raw):
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _amount_from_request(request, query_name, cookie_name):
    if request.GET.get(query_name):
        return _parse_amount(request.GET.get(query_name))
    cookie = request.COOKIES.get(cookie_name)
    if cookie and cookie != "undefined":
        return _parse_amount(cookie)
    return 0.0


class UVAFormView(generic.FormView):
    template_name = 'currencyconverter/uvaform.html'
    form_class = UVAForm
    success_url = '/thanks/'

    def form_valid(self, form):
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        official_rate = _load_rate("USD_OFFICIAL")
        blue_rate = _load_rate("USD_BLUE")
        uva_rate = _load_rate("ARS_UVA")
        official = _usable_quote(official_rate)
        blue = _usable_quote(blue_rate)
        uva = _usable_quote(uva_rate)
        cuota = _amount_from_request(self.request, "cuota", "_cuota__")
        saldo = _amount_from_request(self.request, "saldo", "_deuda__")

        context["cuota"] = cuota
        context["saldo"] = saldo
        context["from_query"] = (
            "cuota" in self.request.GET or "saldo" in self.request.GET
        )
        if uva is None:
            context["cuota_ars_display"] = UNAVAILABLE
        else:
            context["cuota_ars_display"] = _format_ars(cuota * uva)
        if uva is None or official is None:
            context["debt_official_display"] = UNAVAILABLE
        else:
            context["debt_official_display"] = _format_usd(saldo * uva / official)
        if uva is None or blue is None:
            context["debt_blue_display"] = UNAVAILABLE
        else:
            context["debt_blue_display"] = _format_usd(saldo * uva / blue)
        context["uva_rate"] = _rate_presentation(uva_rate, RATE_SOURCES["ARS_UVA"])
        context["official_rate"] = _rate_presentation(
            official_rate, RATE_SOURCES["USD_OFFICIAL"]
        )
        context["blue_rate"] = _rate_presentation(blue_rate, RATE_SOURCES["USD_BLUE"])
        return context

from rest_framework.renderers import TemplateHTMLRenderer, JSONRenderer

class CurrencyViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows currencies to be viewed or edited.
    """
    queryset = Currency.objects.all().order_by('-key')
    serializer_class = CurrencyDetailSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    http_method_names = ['get','post']

    def get_serializer_class(self):
        if self.action == 'list':
            return CurrencySerializer

        return super().get_serializer_class()

class ExchangeRatesViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows ExchangeRates to be viewed or edited.
    """
    queryset = ExchangeRate.objects.all().order_by('-key')
    serializer_class = ExchangeRateSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    http_method_names = ['get','post']

class ExchangeRatesHTMLViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows users to be viewed or edited.
    """
    schema=None # Avoid to be included on Swagger page
    queryset = ExchangeRate.objects.all().order_by('-key')
    serializer_class = ExchangeRateSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    renderer_classes = (TemplateHTMLRenderer,)
    template_name = "currencyconverter/exchangerate_list.html"
    
from django.utils import timezone
from django.http import JsonResponse
from django.contrib.admin.views.decorators import staff_member_required
from datetime import datetime

import requests

def get_ARSUVA_rate():
    response = requests.get('https://www.bancociudad.com.ar/institucional/herramientas/getCotizaciones', verify=True)
    data = response.json()
    uva_value = data['data']['Uva']['compra'].replace('$','').strip().replace(',','.')
    quote = float(uva_value)
    return quote

def update_ARSUSD_rate(now):
    response = requests.get('   https://dolarapi.com/v1/dolares')
    json_obj = response.json()
    for obj in json_obj:
        if obj['casa'] == 'blue':
            data = 'Dolar Blue'
            quote_blue = obj['compra']

        if obj['casa'] == 'oficial':
            data = 'Dolar Oficial'
            quote_green = obj['compra']
    
    for key in ['USD_OFFICIAL','USD_BLUE']:
        query_set = ExchangeRate.objects.filter(key__iexact=key)
        if len(query_set) == 1:
            a_exchangerate = query_set[0]
            if key == 'USD_OFFICIAL':
                a_exchangerate.last_quote = quote_green
            
            if key == 'USD_BLUE':
                a_exchangerate.last_quote = quote_blue

            a_exchangerate.last_update = now
            a_exchangerate.save()

def _update_ARSUSD_rate(now):
    response = requests.get('https://www.dolarsi.com/api/api.php?type=valoresprincipales')
    json_obj = response.json()
    for obj in json_obj:
        if obj['casa']['nombre'] == 'Dolar Blue':
            data = obj['casa']
            quote_blue = float(data['compra'].replace(',','.'))
        
        if obj['casa']['nombre'] == 'Dolar Oficial':
            data = obj['casa']
            quote_green = float(data['compra'].replace(',','.'))

    for key in ['USD_OFFICIAL','USD_BLUE']:
        query_set = ExchangeRate.objects.filter(key__iexact=key)
        if len(query_set) == 1:
            a_exchangerate = query_set[0]
            if key == 'USD_OFFICIAL':
                a_exchangerate.last_quote = quote_green
            
            if key == 'USD_BLUE':
                a_exchangerate.last_quote = quote_blue

            a_exchangerate.last_update = now
            a_exchangerate.save()

@staff_member_required
def update_rates(request):
    now = timezone.now()
    for key in ['ARS_UVA', 'USD_OFFICIAL','USD_BLUE']:
        query_set = ExchangeRate.objects.filter(key__iexact=key)
        if len(query_set) == 1:
            a_exchangerate = query_set[0]
            last_update = a_exchangerate.last_update
            dt_begin = datetime.fromtimestamp(last_update.timestamp())
            dt_end = datetime.fromtimestamp(now.timestamp())
            difference = dt_end - dt_begin
            seconds = difference.total_seconds()
            if seconds > 360:
                if key == 'ARS_UVA':
                    new_quote = get_ARSUVA_rate()
                    a_exchangerate.last_quote = new_quote
                    a_exchangerate.last_update = now
                    a_exchangerate.save()
                else:
                    update_ARSUSD_rate(now)

    data = {
		'ajax_answer': True
	}
    
    return JsonResponse(data)
