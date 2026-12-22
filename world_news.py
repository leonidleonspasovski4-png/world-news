# World News - pulls headlines from news sites all over the world.
# Run it:   python world_news.py
# Then open http://localhost:8000 in your browser.
# Uses only built-in Python (nothing to install).

import gzip
import hashlib
import json
import os
import secrets
import sys
import re
import time
import threading
import html
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# (source name, region, RSS feed address)
FEEDS = [
    ("BBC World", "Global", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Al Jazeera", "Middle East", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("The Guardian", "Europe", "https://www.theguardian.com/world/rss"),
    ("DW", "Europe", "https://rss.dw.com/rdf/rss-en-all"),
    ("France 24", "Europe", "https://www.france24.com/en/rss"),
    ("Euronews", "Europe", "https://www.euronews.com/rss"),
    ("NPR World", "North America", "https://feeds.npr.org/1004/rss.xml"),
    ("New York Times", "North America", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("CBC World", "North America", "https://www.cbc.ca/webfeed/rss/rss-world"),
    ("MercoPress", "South America", "https://en.mercopress.com/rss"),
    ("Buenos Aires Times", "South America", "https://www.batimes.com.ar/feed"),
    ("Africanews", "Africa", "https://www.africanews.com/feed/rss"),
    ("AllAfrica", "Africa", "https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf"),
    ("Times of India", "Asia", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"),
    ("CNA", "Asia", "https://www.channelnewsasia.com/rssfeeds/8395884"),
    ("Japan Times", "Asia", "https://www.japantimes.co.jp/feed/"),
    ("SCMP", "Asia", "https://www.scmp.com/rss/91/feed"),
    ("ABC Australia", "Oceania", "https://www.abc.net.au/news/feed/2942460/rss.xml"),
    ("RNZ", "Oceania", "https://www.rnz.co.nz/rss/world.xml"),
    ("Times of Israel", "Middle East", "https://www.timesofisrael.com/feed/"),
    ("Dawn (Pakistan)", "Asia", "https://www.dawn.com/feeds/home"),
    ("The Hindu (India)", "Asia", "https://www.thehindu.com/news/international/feeder/default.rss"),
    ("Straits Times (Singapore)", "Asia", "https://www.straitstimes.com/news/world/rss.xml"),
    ("Korea Herald", "Asia", "https://www.koreaherald.com/rss/newsAll"),
    ("Bangkok Post (Thailand)", "Asia", "https://www.bangkokpost.com/rss/data/world.xml"),
    ("Daily Maverick (South Africa)", "Africa", "https://www.dailymaverick.co.za/dmrss/"),
    ("Premium Times (Nigeria)", "Africa", "https://www.premiumtimesng.com/feed"),
    ("Mexico News Daily", "North America", "https://mexiconewsdaily.com/feed/"),
    ("The National (UAE)", "Middle East", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml"),
]

FIRST_STORIES = 100  # how many stories travel inside the page (it shows 90 at first)
CACHE_SECONDS = 600  # refresh news every 10 minutes
# The site's public address, used in share previews and for search engines.
SITE = os.environ.get("SITE_URL", "https://world-news-l7tf.onrender.com").rstrip("/")
# Visitor counter: the GoatCounter account name (https://<name>.goatcounter.com). Empty means no counter.
# GoatCounter counts page views without cookies and without following people around.
GOATCOUNTER = os.environ.get("GOATCOUNTER", "worldnews-news")
# Story pages: stories that several newsrooms report are kept, so shared links work after the story leaves the news feeds.
# The free server forgets everything when it restarts, so a GitHub job (.github/workflows/save-stories.yml)
# saves them to the "story-archive" branch, and the site reads them back from there when it starts.
ARCHIVE_URL = os.environ.get("ARCHIVE_URL", "https://raw.githubusercontent.com/leonidleonspasovski4-png/world-news/story-archive/stories.json")
KEEP_DAYS = 90       # how long a story page stays
KEEP_STORIES = 10000  # and how many at most, so the memory can't fill up
# --- Languages: each one has its own newsrooms that really write in that language ---
# code: (name in that language, text direction, newsrooms as (name, region, feed address))
LANGUAGES = {
    "en": ("English", "ltr", FEEDS),
    "es": ("Español", "ltr", [
        ("BBC Mundo", "Global", "https://feeds.bbci.co.uk/mundo/rss.xml"),
        ("DW Español", "Europe", "https://rss.dw.com/rdf/rss-sp-all"),
        ("France 24 Español", "Europe", "https://www.france24.com/es/rss"),
        ("El País", "Europe", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"),
        ("Euronews Español", "Europe", "https://es.euronews.com/rss"),
        ("Infobae", "South America", "https://www.infobae.com/arc/outboundfeeds/rss/"),
    ]),
    "fr": ("Français", "ltr", [
        ("France 24 Français", "Europe", "https://www.france24.com/fr/rss"),
        ("RFI", "Europe", "https://www.rfi.fr/fr/rss"),
        ("BBC Afrique", "Africa", "https://feeds.bbci.co.uk/afrique/rss.xml"),
        ("Le Monde", "Europe", "https://www.lemonde.fr/international/rss_full.xml"),
        ("Radio-Canada", "North America", "https://ici.radio-canada.ca/rss/96"),
        ("Euronews Français", "Europe", "https://fr.euronews.com/rss"),
    ]),
    "de": ("Deutsch", "ltr", [
        ("DW Deutsch", "Europe", "https://rss.dw.com/rdf/rss-de-all"),
        ("tagesschau", "Europe", "https://www.tagesschau.de/xml/rss2"),
        ("Der Spiegel", "Europe", "https://www.spiegel.de/ausland/index.rss"),
        ("NZZ", "Europe", "https://www.nzz.ch/international.rss"),
        ("ORF", "Europe", "https://rss.orf.at/news.xml"),
        ("Die Zeit", "Europe", "https://newsfeed.zeit.de/politik/ausland/index"),
    ]),
    "pt": ("Português", "ltr", [
        ("BBC News Brasil", "Global", "https://feeds.bbci.co.uk/portuguese/rss.xml"),
        ("DW Brasil", "Europe", "https://rss.dw.com/rdf/rss-br-all"),
        ("g1", "South America", "https://g1.globo.com/rss/g1/mundo/"),
        ("Público", "Europe", "https://feeds.feedburner.com/PublicoRSS"),
        ("RTP Notícias", "Europe", "https://www.rtp.pt/noticias/rss/mundo"),
        ("Euronews Português", "Europe", "https://pt.euronews.com/rss"),
    ]),
    "ar": ("العربية", "rtl", [
        ("BBC عربي", "Global", "https://feeds.bbci.co.uk/arabic/rss.xml"),
        ("DW عربية", "Europe", "https://rss.dw.com/rdf/rss-ar-all"),
        ("France 24 عربي", "Europe", "https://www.france24.com/ar/rss"),
        ("الجزيرة", "Middle East", "https://www.aljazeera.net/aljazeerarss/a7c186be-1baa-4bd4-9d80-a84db769f779/73d0e1b4-532f-45ef-b135-bfdff8b8cab9"),
        ("Euronews عربي", "Europe", "https://arabic.euronews.com/rss"),
    ]),
    "ru": ("Русский", "ltr", [
        ("BBC Русская служба", "Global", "https://feeds.bbci.co.uk/russian/rss.xml"),
        ("DW Русский", "Europe", "https://rss.dw.com/rdf/rss-ru-all"),
        ("Meduza", "Europe", "https://meduza.io/rss/all"),
        ("Euronews Русский", "Europe", "https://ru.euronews.com/rss"),
    ]),
    "zh": ("中文", "ltr", [
        ("BBC 中文", "Global", "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"),
        ("DW 中文", "Europe", "https://rss.dw.com/rdf/rss-chi-all"),
        ("RFI 中文", "Europe", "https://www.rfi.fr/cn/rss"),
        ("纽约时报中文网", "North America", "https://cn.nytimes.com/rss/"),
    ]),
    "hi": ("हिन्दी", "ltr", [
        ("BBC हिंदी", "Global", "https://feeds.bbci.co.uk/hindi/rss.xml"),
        ("अमर उजाला", "Asia", "https://www.amarujala.com/rss/world-news.xml"),
        ("NDTV इंडिया", "Asia", "https://feeds.feedburner.com/ndtvkhabar-latest"),
        ("दैनिक भास्कर", "Asia", "https://www.bhaskar.com/rss-v1--category-1061.xml"),
        ("आज तक", "Asia", "https://www.aajtak.in/rssfeeds/?id=home"),
        ("लाइव हिन्दुस्तान", "Asia", "https://feed.livehindustan.com/rss/3127"),
    ]),
    "tr": ("Türkçe", "ltr", [
        ("BBC Türkçe", "Global", "https://feeds.bbci.co.uk/turkce/rss.xml"),
        ("DW Türkçe", "Europe", "https://rss.dw.com/rdf/rss-tur-all"),
        ("Euronews Türkçe", "Europe", "https://tr.euronews.com/rss"),
        ("Anadolu Ajansı", "Europe", "https://www.aa.com.tr/tr/rss/default?cat=dunya"),
    ]),
    "ja": ("日本語", "ltr", [
        ("NHK", "Asia", "https://www3.nhk.or.jp/rss/news/cat6.xml"),
        ("BBC 日本語", "Global", "https://feeds.bbci.co.uk/japanese/rss.xml"),
        ("CNN.co.jp", "North America", "http://feeds.cnn.co.jp/rss/cnn/cnn.rdf"),
    ]),
    "id": ("Bahasa Indonesia", "ltr", [
        ("BBC Indonesia", "Global", "https://feeds.bbci.co.uk/indonesia/rss.xml"),
        ("DW Indonesia", "Europe", "https://rss.dw.com/rdf/rss-ind-all"),
        ("Antara", "Asia", "https://www.antaranews.com/rss/dunia.xml"),
        ("CNN Indonesia", "Asia", "https://www.cnnindonesia.com/internasional/rss"),
    ]),
    "mk": ("Македонски", "ltr", [
        ("МИА", "Europe", "https://mia.mk/feed"),
        ("Слободен печат", "Europe", "https://www.slobodenpecat.mk/feed/"),
        ("Телма", "Europe", "https://telma.com.mk/feed/"),
        ("Нова Македонија", "Europe", "https://www.novamakedonija.com.mk/feed/"),
        ("Фокус", "Europe", "https://fokus.mk/feed/"),
        ("360 степени", "Europe", "https://360stepeni.mk/feed/"),
        ("Канал 5", "Europe", "https://kanal5.com.mk/rss.aspx"),
        ("Плусинфо", "Europe", "https://plusinfo.mk/feed/"),
    ]),
}
ALL_FEEDS = [(code, feed) for code, (_, _, feeds) in LANGUAGES.items() for feed in feeds]


def lang_path(code):
    return "/" if code == "en" else f"/{code}/"


def about_path(code):
    return lang_path(code) + "about"


# The site's own words in each language. {n} is the number of newsrooms; the page fills in the rest.
REGION_KEYS = ["All", "Global", "Europe", "North America", "South America", "Africa", "Middle East", "Asia", "Oceania"]


def words(region_names, **t):
    t["regions"] = dict(zip(REGION_KEYS, region_names.split("|")))
    return t


T = {
    "en": words("All|Global|Europe|North America|South America|Africa|Middle East|Asia|Oceania",
        title="World News: headlines from every continent",
        tagline="The latest headlines from {n} newsrooms around the world, in one place",
        description="The latest world headlines from {n} newsrooms on every continent, in one place. Filter by region or newsroom, updated every 10 minutes.",
        edition="International edition", lang_label="Language", filter_label="Filter stories",
        search_label="Search news", search_ph="Search stories", loading="Loading the latest headlines",
        sources="Sources", src_help="Untick a newsroom to hide its stories. Your choice is saved on this device.",
        show_all="Show all", hide_all="Hide all", back_top="Back to top", cmp_title="How the world reported it",
        copy_link="Copy link", link_copied="Link copied", copy_prompt="Copy this link:", close="Close",
        footer="Headlines link to the original publishers. Updated every 10 minutes.", about="About this site",
        to_dark="Switch to dark mode", to_light="Switch to light mode", dark="Dark mode", light="Light mode",
        also="Also covered by {list}", more_n="{n} more", top="Most covered today", compare="Compare {n} headlines",
        status="{shown} of {total} stories · {sources} sources · updated {time}", part="{a} of {b}", hidden="{n} hidden",
        cmp_meta="{n} newsrooms · {r} regions · oldest first", cmp_meta_one="{n} newsrooms · 1 region · oldest first",
        first="First to report", empty="No stories match. Try another region, a different search word, or show more sources.",
        load_error="Could not load the news. It will try again in a moment.", show_more="Show more stories ({n} left)"),
    "es": words("Todo|Global|Europa|Norteamérica|Sudamérica|África|Oriente Medio|Asia|Oceanía",
        title="World News: titulares de todo el mundo",
        tagline="Los últimos titulares de {n} redacciones en español, en un solo lugar",
        description="Los últimos titulares de {n} redacciones en español, en un solo lugar. Filtra por región o medio; se actualiza cada 10 minutos.",
        edition="Edición en español", lang_label="Idioma", filter_label="Filtrar noticias",
        search_label="Buscar noticias", search_ph="Buscar noticias", loading="Cargando los últimos titulares",
        sources="Medios", src_help="Desmarca un medio para ocultar sus noticias. Tu elección se guarda en este dispositivo.",
        show_all="Mostrar todos", hide_all="Ocultar todos", back_top="Volver arriba", cmp_title="Cómo lo contó cada medio",
        copy_link="Copiar enlace", link_copied="Enlace copiado", copy_prompt="Copia este enlace:", close="Cerrar",
        footer="Los titulares enlazan a los medios originales. Se actualiza cada 10 minutos.", about="Acerca de este sitio",
        to_dark="Cambiar a modo oscuro", to_light="Cambiar a modo claro", dark="Modo oscuro", light="Modo claro",
        also="También lo cubren {list}", more_n="{n} más", top="Lo más cubierto hoy", compare="Comparar {n} titulares",
        status="{shown} de {total} noticias · {sources} medios · actualizado a las {time}", part="{a} de {b}", hidden="{n} ocultos",
        cmp_meta="{n} medios · {r} regiones · primero el más antiguo", cmp_meta_one="{n} medios · 1 región · primero el más antiguo",
        first="Primero en informar", empty="No hay noticias que coincidan. Prueba otra región, otra palabra o muestra más medios.",
        load_error="No se pudieron cargar las noticias. Se volverá a intentar en un momento.", show_more="Mostrar más noticias (quedan {n})"),
    "fr": words("Tout|Monde|Europe|Amérique du Nord|Amérique du Sud|Afrique|Moyen-Orient|Asie|Océanie",
        title="World News : l'actualité du monde entier",
        tagline="Les derniers titres de {n} rédactions francophones, réunis au même endroit",
        description="Les derniers titres de {n} rédactions francophones, réunis au même endroit. Filtrez par région ou par média ; mis à jour toutes les 10 minutes.",
        edition="Édition francophone", lang_label="Langue", filter_label="Filtrer les articles",
        search_label="Rechercher", search_ph="Rechercher un article", loading="Chargement des derniers titres",
        sources="Médias", src_help="Décochez un média pour masquer ses articles. Votre choix est enregistré sur cet appareil.",
        show_all="Tout afficher", hide_all="Tout masquer", back_top="Retour en haut", cmp_title="Comment chaque média l'a raconté",
        copy_link="Copier le lien", link_copied="Lien copié", copy_prompt="Copiez ce lien :", close="Fermer",
        footer="Les titres renvoient vers les médias d'origine. Mis à jour toutes les 10 minutes.", about="À propos du site",
        to_dark="Passer en mode sombre", to_light="Passer en mode clair", dark="Mode sombre", light="Mode clair",
        also="Également couvert par {list}", more_n="{n} autres", top="Les sujets les plus couverts aujourd'hui", compare="Comparer {n} titres",
        status="{shown} articles sur {total} · {sources} médias · mis à jour à {time}", part="{a} sur {b}", hidden="{n} masqués",
        cmp_meta="{n} médias · {r} régions · du plus ancien au plus récent", cmp_meta_one="{n} médias · 1 région · du plus ancien au plus récent",
        first="Premier à en parler", empty="Aucun article ne correspond. Essayez une autre région, un autre mot ou affichez plus de médias.",
        load_error="Impossible de charger l'actualité. Nouvel essai dans un instant.", show_more="Afficher plus d'articles (encore {n})"),
    "de": words("Alle|Global|Europa|Nordamerika|Südamerika|Afrika|Naher Osten|Asien|Ozeanien",
        title="World News: Nachrichten aus aller Welt",
        tagline="Die neuesten Schlagzeilen von {n} deutschsprachigen Redaktionen an einem Ort",
        description="Die neuesten Schlagzeilen von {n} deutschsprachigen Redaktionen an einem Ort. Nach Region oder Medium filtern, alle 10 Minuten aktualisiert.",
        edition="Deutschsprachige Ausgabe", lang_label="Sprache", filter_label="Meldungen filtern",
        search_label="Nachrichten suchen", search_ph="Meldungen suchen", loading="Die neuesten Schlagzeilen werden geladen",
        sources="Quellen", src_help="Entferne den Haken bei einer Redaktion, um ihre Meldungen auszublenden. Deine Auswahl wird auf diesem Gerät gespeichert.",
        show_all="Alle zeigen", hide_all="Alle ausblenden", back_top="Nach oben", cmp_title="Wie die Redaktionen berichteten",
        copy_link="Link kopieren", link_copied="Link kopiert", copy_prompt="Diesen Link kopieren:", close="Schließen",
        footer="Die Schlagzeilen verlinken auf die Originalquellen. Alle 10 Minuten aktualisiert.", about="Über diese Seite",
        to_dark="Zum dunklen Modus wechseln", to_light="Zum hellen Modus wechseln", dark="Dunkler Modus", light="Heller Modus",
        also="Auch berichtet von {list}", more_n="{n} weiteren", top="Heute am meisten berichtet", compare="{n} Schlagzeilen vergleichen",
        status="{shown} von {total} Meldungen · {sources} Quellen · aktualisiert {time}", part="{a} von {b}", hidden="{n} ausgeblendet",
        cmp_meta="{n} Redaktionen · {r} Regionen · älteste zuerst", cmp_meta_one="{n} Redaktionen · 1 Region · älteste zuerst",
        first="Zuerst berichtet", empty="Keine passenden Meldungen. Versuche eine andere Region, ein anderes Suchwort oder zeige mehr Quellen.",
        load_error="Die Nachrichten konnten nicht geladen werden. Gleich wird es erneut versucht.", show_more="Mehr Meldungen zeigen (noch {n})"),
    "pt": words("Tudo|Global|Europa|América do Norte|América do Sul|África|Oriente Médio|Ásia|Oceania",
        title="World News: notícias de todo o mundo",
        tagline="As últimas manchetes de {n} redações em português, num só lugar",
        description="As últimas manchetes de {n} redações em português, num só lugar. Filtre por região ou veículo; atualizado a cada 10 minutos.",
        edition="Edição em português", lang_label="Idioma", filter_label="Filtrar notícias",
        search_label="Pesquisar notícias", search_ph="Pesquisar notícias", loading="Carregando as últimas manchetes",
        sources="Fontes", src_help="Desmarque um veículo para ocultar as notícias dele. Sua escolha fica salva neste dispositivo.",
        show_all="Mostrar todas", hide_all="Ocultar todas", back_top="Voltar ao topo", cmp_title="Como cada redação noticiou",
        copy_link="Copiar link", link_copied="Link copiado", copy_prompt="Copie este link:", close="Fechar",
        footer="As manchetes levam aos veículos originais. Atualizado a cada 10 minutos.", about="Sobre este site",
        to_dark="Mudar para o modo escuro", to_light="Mudar para o modo claro", dark="Modo escuro", light="Modo claro",
        also="Também noticiado por {list}", more_n="mais {n}", top="Mais noticiado hoje", compare="Comparar {n} manchetes",
        status="{shown} de {total} notícias · {sources} fontes · atualizado às {time}", part="{a} de {b}", hidden="{n} ocultas",
        cmp_meta="{n} redações · {r} regiões · da mais antiga para a mais recente", cmp_meta_one="{n} redações · 1 região · da mais antiga para a mais recente",
        first="Primeiro a noticiar", empty="Nenhuma notícia encontrada. Tente outra região, outra palavra ou mostre mais fontes.",
        load_error="Não foi possível carregar as notícias. Uma nova tentativa será feita em instantes.", show_more="Mostrar mais notícias (faltam {n})"),
    "ar": words("الكل|عالمي|أوروبا|أمريكا الشمالية|أمريكا الجنوبية|أفريقيا|الشرق الأوسط|آسيا|أوقيانوسيا",
        title="World News: عناوين الأخبار من كل القارات",
        tagline="أحدث العناوين من {n} غرف أخبار باللغة العربية، في مكان واحد",
        description="أحدث العناوين من {n} غرف أخبار باللغة العربية في مكان واحد. صنّف حسب المنطقة أو المصدر، ويُحدَّث كل 10 دقائق.",
        edition="الطبعة العربية", lang_label="اللغة", filter_label="تصفية الأخبار",
        search_label="ابحث في الأخبار", search_ph="ابحث في الأخبار", loading="جارٍ تحميل أحدث العناوين",
        sources="المصادر", src_help="أزل العلامة عن مصدر لإخفاء أخباره. يُحفظ اختيارك على هذا الجهاز.",
        show_all="إظهار الكل", hide_all="إخفاء الكل", back_top="العودة إلى الأعلى", cmp_title="كيف نقلت كل وسيلة الخبر",
        copy_link="نسخ الرابط", link_copied="تم نسخ الرابط", copy_prompt="انسخ هذا الرابط:", close="إغلاق",
        footer="تنقلك العناوين إلى المصادر الأصلية. يُحدَّث كل 10 دقائق.", about="عن هذا الموقع",
        to_dark="التبديل إلى الوضع الداكن", to_light="التبديل إلى الوضع الفاتح", dark="الوضع الداكن", light="الوضع الفاتح",
        also="غطّاه أيضًا {list}", more_n="{n} آخرون", top="الأكثر تغطية اليوم", compare="قارن العناوين ({n})",
        status="{shown} من {total} خبرًا · المصادر: {sources} · آخر تحديث {time}", part="{a} من {b}", hidden="مخفية: {n}",
        cmp_meta="عدد المصادر: {n} · عدد المناطق: {r} · الأقدم أولًا", cmp_meta_one="عدد المصادر: {n} · عدد المناطق: 1 · الأقدم أولًا",
        first="أول من نشر", empty="لا توجد أخبار مطابقة. جرّب منطقة أخرى أو كلمة بحث مختلفة أو أظهر مصادر أكثر.",
        load_error="تعذّر تحميل الأخبار. ستُعاد المحاولة بعد قليل.", show_more="عرض المزيد من الأخبار (المتبقي {n})"),
    "ru": words("Все|Мир|Европа|Северная Америка|Южная Америка|Африка|Ближний Восток|Азия|Океания",
        title="World News: новости со всех континентов",
        tagline="Свежие заголовки русскоязычных редакций ({n}) в одном месте",
        description="Свежие заголовки русскоязычных редакций ({n}) в одном месте. Фильтр по региону и изданию, обновление каждые 10 минут.",
        edition="Русское издание", lang_label="Язык", filter_label="Фильтр новостей",
        search_label="Поиск новостей", search_ph="Поиск новостей", loading="Загружаем свежие заголовки",
        sources="Источники", src_help="Снимите отметку с издания, чтобы скрыть его новости. Выбор сохраняется на этом устройстве.",
        show_all="Показать все", hide_all="Скрыть все", back_top="Наверх", cmp_title="Как об этом сообщили разные издания",
        copy_link="Копировать ссылку", link_copied="Ссылка скопирована", copy_prompt="Скопируйте ссылку:", close="Закрыть",
        footer="Заголовки ведут на сайты изданий. Обновление каждые 10 минут.", about="О сайте",
        to_dark="Включить тёмную тему", to_light="Включить светлую тему", dark="Тёмная тема", light="Светлая тема",
        also="Также пишут: {list}", more_n="ещё {n}", top="Главные темы дня", compare="Сравнить заголовки ({n})",
        status="Новостей: {shown} из {total} · источников: {sources} · обновлено в {time}", part="{a} из {b}", hidden="скрыто: {n}",
        cmp_meta="Изданий: {n} · регионов: {r} · сначала ранние", cmp_meta_one="Изданий: {n} · регионов: 1 · сначала ранние",
        first="Сообщили первыми", empty="Ничего не найдено. Выберите другой регион, другое слово или покажите больше источников.",
        load_error="Не удалось загрузить новости. Скоро попробуем снова.", show_more="Показать ещё (осталось {n})"),
    "zh": words("全部|全球|欧洲|北美|南美|非洲|中东|亚洲|大洋洲",
        title="World News：来自各大洲的新闻头条",
        tagline="汇集 {n} 家中文新闻机构的最新头条",
        description="汇集 {n} 家中文新闻机构的最新头条。可按地区或媒体筛选，每 10 分钟更新一次。",
        edition="中文版", lang_label="语言", filter_label="筛选新闻",
        search_label="搜索新闻", search_ph="搜索新闻", loading="正在加载最新头条",
        sources="来源", src_help="取消勾选某家媒体即可隐藏其新闻。你的选择会保存在此设备上。",
        show_all="全部显示", hide_all="全部隐藏", back_top="回到顶部", cmp_title="各家媒体如何报道",
        copy_link="复制链接", link_copied="链接已复制", copy_prompt="复制此链接：", close="关闭",
        footer="头条链接至原始发布媒体。每 10 分钟更新一次。", about="关于本站",
        to_dark="切换到深色模式", to_light="切换到浅色模式", dark="深色模式", light="浅色模式",
        also="其他报道媒体：{list}", more_n="另外 {n} 家", top="今日报道最多", compare="比较 {n} 条标题",
        status="{shown} / {total} 条新闻 · {sources} 个来源 · 更新于 {time}", part="{a} / {b}", hidden="已隐藏 {n} 个",
        cmp_meta="{n} 家媒体 · {r} 个地区 · 按时间先后", cmp_meta_one="{n} 家媒体 · 1 个地区 · 按时间先后",
        first="最先报道", empty="没有符合条件的新闻。请换个地区、换个关键词，或显示更多来源。",
        load_error="无法加载新闻，稍后将自动重试。", show_more="显示更多新闻（还有 {n} 条）"),
    "hi": words("सभी|वैश्विक|यूरोप|उत्तरी अमेरिका|दक्षिण अमेरिका|अफ़्रीका|मध्य पूर्व|एशिया|ओशिनिया",
        title="World News: हर महाद्वीप की सुर्खियाँ",
        tagline="{n} हिंदी समाचार संस्थानों की ताज़ा सुर्खियाँ, एक ही जगह",
        description="{n} हिंदी समाचार संस्थानों की ताज़ा सुर्खियाँ, एक ही जगह। क्षेत्र या स्रोत के अनुसार छाँटें, हर 10 मिनट में अपडेट।",
        edition="हिंदी संस्करण", lang_label="भाषा", filter_label="ख़बरें छाँटें",
        search_label="ख़बरें खोजें", search_ph="ख़बरें खोजें", loading="ताज़ा सुर्खियाँ लोड हो रही हैं",
        sources="स्रोत", src_help="किसी स्रोत की ख़बरें छिपाने के लिए उसका निशान हटाएँ। आपकी पसंद इसी डिवाइस पर सहेजी जाती है।",
        show_all="सभी दिखाएँ", hide_all="सभी छिपाएँ", back_top="ऊपर जाएँ", cmp_title="किसने इसे कैसे बताया",
        copy_link="लिंक कॉपी करें", link_copied="लिंक कॉपी हो गया", copy_prompt="यह लिंक कॉपी करें:", close="बंद करें",
        footer="सुर्खियाँ मूल प्रकाशकों से जुड़ी हैं। हर 10 मिनट में अपडेट।", about="इस साइट के बारे में",
        to_dark="डार्क मोड चालू करें", to_light="लाइट मोड चालू करें", dark="डार्क मोड", light="लाइट मोड",
        also="इन्होंने भी कवर किया: {list}", more_n="{n} और", top="आज सबसे ज़्यादा कवर की गई ख़बरें", compare="{n} सुर्खियों की तुलना करें",
        status="{total} में से {shown} ख़बरें · {sources} स्रोत · {time} पर अपडेट", part="{b} में से {a}", hidden="{n} छिपे हुए",
        cmp_meta="{n} समाचार संस्थान · {r} क्षेत्र · सबसे पुरानी पहले", cmp_meta_one="{n} समाचार संस्थान · 1 क्षेत्र · सबसे पुरानी पहले",
        first="सबसे पहले बताया", empty="कोई ख़बर नहीं मिली। कोई और क्षेत्र या शब्द आज़माएँ, या ज़्यादा स्रोत दिखाएँ।",
        load_error="ख़बरें लोड नहीं हो सकीं। थोड़ी देर में फिर कोशिश होगी।", show_more="और ख़बरें दिखाएँ ({n} बाकी)"),
    "tr": words("Tümü|Küresel|Avrupa|Kuzey Amerika|Güney Amerika|Afrika|Orta Doğu|Asya|Okyanusya",
        title="World News: tüm kıtalardan manşetler",
        tagline="{n} Türkçe haber kuruluşundan en son manşetler, tek bir yerde",
        description="{n} Türkçe haber kuruluşundan en son manşetler, tek bir yerde. Bölgeye veya kaynağa göre filtreleyin; her 10 dakikada güncellenir.",
        edition="Türkçe baskı", lang_label="Dil", filter_label="Haberleri filtrele",
        search_label="Haber ara", search_ph="Haber ara", loading="En son manşetler yükleniyor",
        sources="Kaynaklar", src_help="Bir kaynağın haberlerini gizlemek için işaretini kaldırın. Seçiminiz bu cihazda saklanır.",
        show_all="Tümünü göster", hide_all="Tümünü gizle", back_top="Başa dön", cmp_title="Her kaynak nasıl haber yaptı",
        copy_link="Bağlantıyı kopyala", link_copied="Bağlantı kopyalandı", copy_prompt="Bu bağlantıyı kopyalayın:", close="Kapat",
        footer="Manşetler orijinal yayıncılara bağlanır. Her 10 dakikada güncellenir.", about="Bu site hakkında",
        to_dark="Koyu moda geç", to_light="Açık moda geç", dark="Koyu mod", light="Açık mod",
        also="Bu haberi verenler: {list}", more_n="{n} kaynak daha", top="Bugün en çok haberleştirilenler", compare="{n} manşeti karşılaştır",
        status="{total} haberden {shown} · {sources} kaynak · {time} itibarıyla güncel", part="{a}/{b}", hidden="{n} gizli",
        cmp_meta="{n} haber kuruluşu · {r} bölge · en eskiden yeniye", cmp_meta_one="{n} haber kuruluşu · 1 bölge · en eskiden yeniye",
        first="İlk haber veren", empty="Eşleşen haber yok. Başka bir bölge ya da kelime deneyin veya daha fazla kaynak gösterin.",
        load_error="Haberler yüklenemedi. Birazdan yeniden denenecek.", show_more="Daha fazla haber göster ({n} kaldı)"),
    "ja": words("すべて|国際|ヨーロッパ|北米|南米|アフリカ|中東|アジア|オセアニア",
        title="World News：世界各地のニュース見出し",
        tagline="日本語の報道機関 {n} 社の最新見出しをひとつの場所に",
        description="日本語の報道機関 {n} 社の最新見出しをひとつの場所に。地域や媒体で絞り込めて、10 分ごとに更新されます。",
        edition="日本語版", lang_label="言語", filter_label="ニュースを絞り込む",
        search_label="ニュースを検索", search_ph="ニュースを検索", loading="最新の見出しを読み込んでいます",
        sources="媒体", src_help="チェックを外すと、その媒体のニュースが非表示になります。選択はこの端末に保存されます。",
        show_all="すべて表示", hide_all="すべて非表示", back_top="ページの先頭へ", cmp_title="各媒体はどう伝えたか",
        copy_link="リンクをコピー", link_copied="コピーしました", copy_prompt="このリンクをコピーしてください：", close="閉じる",
        footer="見出しは元の配信元にリンクしています。10 分ごとに更新。", about="このサイトについて",
        to_dark="ダークモードに切り替え", to_light="ライトモードに切り替え", dark="ダークモード", light="ライトモード",
        also="ほかに報じた媒体：{list}", more_n="ほか {n} 社", top="今日最も多く報じられたニュース", compare="{n} 件の見出しを比較",
        status="{total} 件中 {shown} 件 · 媒体 {sources} · {time} 更新", part="{b} 中 {a}", hidden="{n} 件非表示",
        cmp_meta="{n} 媒体 · {r} 地域 · 古い順", cmp_meta_one="{n} 媒体 · 1 地域 · 古い順",
        first="最初に報道", empty="該当するニュースがありません。別の地域やキーワードを試すか、表示する媒体を増やしてください。",
        load_error="ニュースを読み込めませんでした。まもなく再試行します。", show_more="さらに表示（残り {n} 件）"),
    "id": words("Semua|Global|Eropa|Amerika Utara|Amerika Selatan|Afrika|Timur Tengah|Asia|Oseania",
        title="World News: berita utama dari seluruh benua",
        tagline="Berita utama terbaru dari {n} redaksi berbahasa Indonesia, dalam satu tempat",
        description="Berita utama terbaru dari {n} redaksi berbahasa Indonesia, dalam satu tempat. Saring menurut wilayah atau media, diperbarui setiap 10 menit.",
        edition="Edisi bahasa Indonesia", lang_label="Bahasa", filter_label="Saring berita",
        search_label="Cari berita", search_ph="Cari berita", loading="Memuat berita utama terbaru",
        sources="Sumber", src_help="Hapus centang pada media untuk menyembunyikan beritanya. Pilihan Anda disimpan di perangkat ini.",
        show_all="Tampilkan semua", hide_all="Sembunyikan semua", back_top="Kembali ke atas", cmp_title="Bagaimana tiap media memberitakannya",
        copy_link="Salin tautan", link_copied="Tautan disalin", copy_prompt="Salin tautan ini:", close="Tutup",
        footer="Judul berita mengarah ke penerbit aslinya. Diperbarui setiap 10 menit.", about="Tentang situs ini",
        to_dark="Beralih ke mode gelap", to_light="Beralih ke mode terang", dark="Mode gelap", light="Mode terang",
        also="Juga diberitakan oleh {list}", more_n="{n} lainnya", top="Paling banyak diberitakan hari ini", compare="Bandingkan {n} judul",
        status="{shown} dari {total} berita · {sources} sumber · diperbarui {time}", part="{a} dari {b}", hidden="{n} disembunyikan",
        cmp_meta="{n} redaksi · {r} wilayah · dari yang terlama", cmp_meta_one="{n} redaksi · 1 wilayah · dari yang terlama",
        first="Pertama memberitakan", empty="Tidak ada berita yang cocok. Coba wilayah lain, kata lain, atau tampilkan lebih banyak sumber.",
        load_error="Berita tidak dapat dimuat. Akan dicoba lagi sebentar lagi.", show_more="Tampilkan lebih banyak ({n} lagi)"),
    "mk": words("Сите|Глобално|Европа|Северна Америка|Јужна Америка|Африка|Близок Исток|Азија|Океанија",
        title="World News: наслови од сите континенти",
        tagline="Најновите наслови од {n} македонски редакции, на едно место",
        description="Најновите наслови од {n} македонски редакции, на едно место. Филтрирајте по регион или медиум, се ажурира на секои 10 минути.",
        edition="Македонско издание", lang_label="Јазик", filter_label="Филтрирај вести",
        search_label="Пребарај вести", search_ph="Пребарај вести", loading="Се вчитуваат најновите наслови",
        sources="Извори", src_help="Отштиклирајте медиум за да ги скриете неговите вести. Изборот се зачувува на овој уред.",
        show_all="Прикажи ги сите", hide_all="Скриј ги сите", back_top="Назад на врвот", cmp_title="Како известија различните медиуми",
        copy_link="Копирај линк", link_copied="Линкот е копиран", copy_prompt="Копирајте го линкот:", close="Затвори",
        footer="Насловите водат до оригиналните медиуми. Се ажурира на секои 10 минути.", about="За страницата",
        to_dark="Префрли на темен режим", to_light="Префрли на светол режим", dark="Темен режим", light="Светол режим",
        also="Исто така објавија {list}", more_n="уште {n}", top="Најмногу објавувано денес", compare="Спореди наслови ({n})",
        status="{shown} од {total} вести · извори: {sources} · ажурирано во {time}", part="{a} од {b}", hidden="скриени: {n}",
        cmp_meta="Медиуми: {n} · региони: {r} · од најстарите", cmp_meta_one="Медиуми: {n} · региони: 1 · од најстарите",
        first="Прв објави", empty="Нема вести што одговараат. Пробајте друг регион, друг збор или прикажете повеќе извори.",
        load_error="Вестите не можеа да се вчитаат. Ќе се обиде повторно наскоро.", show_more="Прикажи повеќе вести (уште {n})",
        # Some browsers (like Chrome) don't know Macedonian dates, so the site brings its own words.
        days="недела|понеделник|вторник|среда|четврток|петок|сабота",
        months="јануари|февруари|март|април|мај|јуни|јули|август|септември|октомври|ноември|декември",
        ago_minute="пред {n} мин.", ago_hour="пред {n} ч.", ago_day="пред {n} д."),
}
OWN_DATE_WORDS = {"days", "months", "ago_minute", "ago_hour", "ago_day"}  # optional, for languages browsers may not know
assert set(T) == set(LANGUAGES) and all(set(T[c]) - OWN_DATE_WORDS == set(T["en"]) for c in T), "every language needs every phrase"

cache = {"time": 0, "articles": [], "langs": {}}


def clean(text):
    """Remove HTML tags and extra spaces from a piece of text."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def child_text(item, *names):
    """Find the first matching child tag (ignores XML namespaces)."""
    for child in item:
        tag = child.tag.split("}")[-1]
        if tag in names:
            if tag == "link" and not (child.text or "").strip():
                return child.get("href", "")  # Atom feeds keep the link here
            return child.text or ""
    return ""


IMG_IN_TEXT = re.compile(r"""<img[^>]+src=["'](https://[^"']+)""", re.I)


IMG_FILE = re.compile(r"\.(jpe?g|png|webp)(\?|$)", re.I)

# Some sites send a small preview picture, but the same picture also exists in a bigger size.
BIGGER = [
    (re.compile(r"(ichef\.bbci\.co\.uk/(?:ace/standard|news))/\d+/"), r"\1/976/"),       # BBC: 240px -> 976px
    (re.compile(r"(fotos\.perfil\.com/.+?/trim)/\d+/\d+/"), r"\1/1140/641/"),          # Buenos Aires Times
]


def bigger(url):
    for pattern, replacement in BIGGER:
        url = pattern.sub(replacement, url)
    return url


def find_image(item):
    """Find the biggest picture for a story: media tags, an enclosure, or an <img> in the text."""
    best_url, best_size = "", 0
    for child in item.iter():
        tag = child.tag.split("}")[-1]
        url = child.get("url", "")
        if not url.startswith("https://") or tag not in ("thumbnail", "content", "enclosure"):
            continue
        is_image = (child.get("medium") == "image" or child.get("type", "").startswith("image")
                    or tag == "thumbnail" or IMG_FILE.search(url))
        if not is_image:
            continue
        try:
            size = int(child.get("width") or 0)
        except ValueError:
            size = 0
        if not size:  # no width given: full pictures usually beat thumbnails
            size = 200 if tag == "thumbnail" else 800
        if size > best_size:
            best_url, best_size = url, size
    if not best_url:
        match = IMG_IN_TEXT.search(child_text(item, "description", "summary", "encoded"))
        best_url = match.group(1) if match else ""
    return bigger(best_url)


def to_timestamp(date_text):
    try:
        return parsedate_to_datetime(date_text).timestamp()
    except Exception:
        pass
    try:  # ISO style dates like 2026-12-18T10:00:00Z
        from datetime import datetime
        return datetime.fromisoformat(date_text.strip().replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


# Some news sites block requests that don't look like a normal web browser.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
    "Accept-Language": "en-US,en;q=0.9",
}
feed_status = {}  # source name -> "ok: N stories" or the error, shown at /api/status

# If a site blocks our server, get the same site's stories from news search sites instead:
# Bing News first (it has pictures and the real article links), then Google News for more stories.
BACKUP = {
    "Premium Times (Nigeria)": "premiumtimesng.com",
    "AllAfrica": "allafrica.com",
    "Times of Israel": "timesofisrael.com",
}


def bing_url(site):
    return f"https://www.bing.com/news/search?q=site%3a{site}&format=rss&setlang=en&count=50"


def google_url(site):
    return f"https://news.google.com/rss/search?q=site:{site}+when:2d&hl=en-US&gl=US&ceid=US:en"


MAX_FEED_BYTES = 5_000_000  # a news feed is far smaller; refuse anything bigger so one bad feed can't fill the memory


def load_xml(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read(MAX_FEED_BYTES + 1)
    if len(body) > MAX_FEED_BYTES:
        raise ValueError("feed is too big")
    return ET.fromstring(body)


def read_items(root, name, region, kind="site"):
    """Turn a feed into story dictionaries. kind is "site", "bing" or "google"."""
    articles = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        title = clean(child_text(item, "title"))
        link = child_text(item, "link").strip()
        if not title or not WEB_ADDRESS.match(link):  # only http(s) links, never "javascript:" and the like
            continue
        if SPONSORED.search(link):  # skip paid ads dressed up as news
            continue
        summary = short(clean(child_text(item, "description", "summary")))
        image = find_image(item)
        if kind == "google":  # Google adds " - Site Name" to titles and repeats the title as the summary
            title = title.rsplit(" - ", 1)[0]
            summary = ""
        if kind == "bing":
            # Bing links go through bing.com; the real article address is in the "url" part.
            real = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [""])[0]
            if WEB_ADDRESS.match(real):
                link = real
            picture = child_text(item, "Image").strip()
            if picture.startswith("http://www.bing.com/th?"):
                image = "https://" + picture[len("http://"):] + "&w=800&h=450&c=14"
        articles.append({
            "title": title,
            "link": link,
            "summary": summary,
            "time": to_timestamp(child_text(item, "pubDate", "published", "updated", "date")),
            "image": image,
            "source": name,
            "region": region,
        })
    return articles


WEB_ADDRESS = re.compile(r"https?://[^\s]+$", re.I)
SPONSORED = re.compile(r"/(promoted|sponsored|partner-content|advertorial)s?/", re.I)
LEFTOVER = re.compile(r"\s*(The post .{0,300}? appeared first on .{0,80}?\.?\s*$|Continue reading\W*$|Read more\W*$)", re.I)


def short(text, limit=280):
    """Cut long summaries at a whole word and add "…", instead of stopping mid-word."""
    text = LEFTOVER.sub("", text)  # remove "The post … appeared first on …" and "Read more" leftovers
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:-") + "…"


def same_story(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())[:60]


def fetch_backup(name, region):
    site = BACKUP[name]
    articles, used = [], []
    for kind, url in (("bing", bing_url(site)), ("google", google_url(site))):
        try:
            found = read_items(load_xml(url), name, region, kind)
        except Exception as error:
            print(f"  {name}: {kind} backup failed: {error}")
            continue
        seen = {same_story(a["title"]) for a in articles}
        articles += [a for a in found if same_story(a["title"]) not in seen]
        used.append("Bing News" if kind == "bing" else "Google News")
    if not articles:
        raise RuntimeError("backups failed too")
    # Only 40 stories per source are shown, so keep every story that has a picture.
    with_pics = [a for a in articles if a["image"]]
    without = sorted((a for a in articles if not a["image"]), key=lambda a: a["time"], reverse=True)
    articles = with_pics + without[:max(0, 40 - len(with_pics))]
    articles.sort(key=lambda a: a["time"], reverse=True)
    return articles, " and ".join(used)


def fetch_feed(feed):
    name, region, url = feed
    via = ""
    try:
        articles = read_items(load_xml(url), name, region)
    except Exception as error:
        try:
            if name not in BACKUP:
                raise
            articles, via = fetch_backup(name, region)
        except Exception:
            print(f"  could not load {name}: {error}")
            feed_status[name] = f"error: {error}"
            return []
    pictures = sum(1 for a in articles if a["image"])
    print(f"  {name}: {len(articles)} stories")
    feed_status[name] = f"ok: {len(articles)} stories, {pictures} with pictures" + (f" (through {via})" if via else "")
    return articles[:40]


# --- Grouping: the same event reported by several newsrooms becomes one story ---
# Words that say nothing about which event a headline is about.
STOP_WORDS = set("""a an the and or but of to in on at for from with by as is are was were be been being has have had
it its this that these those than then there their they them he she his her him we our you your i not no
after over into about amid against before during under up down out off new says said say will would could
can may might more most just also how why what who whom when where which while all any some one two three
first last year years day days week weeks month time live latest news report reports update updates video
watch photos opinion analysis explainer explained us u s january february march april may june july august
september october november december today quiz
el la los las del por con una para que como sus les des une pour dans sur avec est qui aux par
der die das den dem und von mit für ist auf ein eine bei nach aus wie
os as um uma com não dos das nos pelo pela mais""".split())


def key_words(title):
    """The important words of a headline, cut to 6 letters so "sentenced" and "sentences" match."""
    # Letters of any alphabet count (é, ü, Cyrillic, Arabic...), so other languages group too.
    words = re.findall(r"[^\W_]+", title.lower().replace("\u2019", "'").replace("'s ", " "))
    return {w[:6] for w in words
            if w not in STOP_WORDS and (len(w) > 2 or w.isdigit()) and not re.fullmatch(r"(19|20)[0-9][0-9]", w)}


def group_stories(articles):
    """Put headlines about the same event together. The best one leads, the others go in "also"."""
    words = [key_words(a["title"]) for a in articles]
    # How many headlines use each word today: words in many headlines (like "Trump") count for less.
    used = {}
    for ws in words:
        for w in ws:
            used[w] = used.get(w, 0) + 1
    groups = []
    for article, ws in zip(articles, words):
        best, best_score = None, 0
        for group in groups:
            if abs(group["time"] - article["time"]) > 2 * 86400:
                continue
            for other in group["words"]:
                shared = ws & other
                if len(shared) < 3:
                    continue
                score = len(shared) / min(len(ws), len(other))
                weight = sum(1 if used[w] <= 12 else 0.5 for w in shared)
                if score >= 0.6 and weight >= 2.5 and score > best_score:
                    best, best_score = group, score
        if best:
            best["members"].append(article)
            best["words"].append(ws)
        else:
            groups.append({"time": article["time"], "members": [article], "words": [ws]})
    stories = []
    for group in groups:
        # Lead with the newest version that has a picture; one link per newsroom in "also".
        members = sorted(group["members"], key=lambda a: (not a["image"], -a["time"]))
        lead, also, seen = dict(members[0]), [], {members[0]["source"]}
        for m in members[1:]:
            if m["source"] not in seen:
                seen.add(m["source"])
                also.append(m)
        lead["also"] = also
        stories.append(lead)
    stories.sort(key=lambda a: a["time"], reverse=True)
    return stories


# --- The archive: every story that two or more newsrooms reported gets its own lasting page ---
# One archived story: {"id", "lang", "start", "changed", "main", "image", "versions": [one per newsroom, oldest first]}
ARCHIVE = {}      # story id -> archived story
STORY_OF = {}     # key of any headline's link -> the id of the story it belongs to
archive_read = {"done": False}  # True once the saved stories have been read back
VERSION_KEYS = ("title", "link", "summary", "time", "source", "region")


def link_key(code, link):
    """A short, stable code for one headline. A story's id is the key of its first headline."""
    return hashlib.sha256(f"{code} {link}".encode()).hexdigest()[:10]


def keep_story(story):
    ARCHIVE[story["id"]] = story
    for v in story["versions"]:
        STORY_OF.setdefault(link_key(story["lang"], v["link"]), story["id"])


def add_versions(story, versions):
    """Add newsrooms that aren't in the story yet, and take over corrected headlines. True if anything changed."""
    have, changed = {v["source"]: v for v in story["versions"]}, False
    for v in versions:
        v = {k: v[k] for k in VERSION_KEYS}
        old = have.get(v["source"])
        if old is None:
            if v["time"] and story["start"] and abs(v["time"] - story["start"]) > 3 * 86400:
                continue  # days later it's a new chapter, not the same story
            story["versions"] = story["versions"] + [v]
            have[v["source"]] = v
            changed = True
        elif old["link"] == v["link"] and (old["title"], old["summary"]) != (v["title"], v["summary"]):
            old.update(title=v["title"], summary=v["summary"])
            changed = True
    if changed:
        story["versions"] = sorted(story["versions"], key=lambda v: v["time"] or float("inf"))
    return changed


def remember(code, stories):
    """Keep every story that several newsrooms report, and give it the id of its page."""
    taken = set()
    for s in stories:
        if not s["also"]:
            continue
        group = [s] + s["also"]
        known = [STORY_OF[k] for k in (link_key(code, v["link"]) for v in group) if STORY_OF.get(k) in ARCHIVE]
        free = [i for i in known if i not in taken]
        if free:
            story = ARCHIVE[max(free, key=free.count)]
            changed = add_versions(story, group)
            if not story["image"] and s["image"]:
                story.update(image=s["image"], main=s["link"])
                changed = True
            if changed:
                story["changed"] = int(time.time())
        else:
            new = [v for v in group if link_key(code, v["link"]) not in STORY_OF]
            if not new:  # all its headlines already belong to another story's page
                s["id"] = known[0]
                continue
            first = min(new, key=lambda v: v["time"] or float("inf"))
            story = {"id": link_key(code, first["link"]), "lang": code, "start": first["time"] or int(time.time()),
                     "changed": int(time.time()), "main": s["link"], "image": s["image"], "versions": []}
            add_versions(story, group)
        for v in group:
            STORY_OF.setdefault(link_key(code, v["link"]), story["id"])
        keep_story(story)
        taken.add(story["id"])
        s["id"] = story["id"]


def good_story(s):
    """Saved stories are checked before use, like everything else that comes from outside."""
    try:
        return (re.fullmatch(r"[0-9a-f]{10}", s["id"]) and s["lang"] in LANGUAGES and len(s["versions"]) >= 2
                and isinstance(s["start"], (int, float)) and isinstance(s["changed"], (int, float))
                and isinstance(s["main"], str) and isinstance(s["image"], str)
                and all(isinstance(v["time"], (int, float)) and v["region"] in REGION_KEYS and WEB_ADDRESS.match(v["link"])
                        and all(isinstance(v[k], str) for k in ("title", "summary", "source")) for v in s["versions"]))
    except (KeyError, TypeError):
        return False


def merge_archive(saved):
    for s in saved:
        if not good_story(s):
            continue
        mine = ARCHIVE.get(s["id"])
        if mine:
            add_versions(mine, s["versions"])
            mine["changed"] = max(mine["changed"], s["changed"])
        else:
            keep_story(s)


def tidy_archive():
    """Drop stories older than KEEP_DAYS, and the oldest ones if there are too many."""
    newest = sorted(list(ARCHIVE.values()), key=lambda s: s["start"], reverse=True)
    limit = time.time() - KEEP_DAYS * 86400
    gone = {s["id"] for i, s in enumerate(newest) if s["start"] < limit or i >= KEEP_STORIES}
    for i in gone:
        ARCHIVE.pop(i, None)
    if gone:
        for k in [k for k, i in list(STORY_OF.items()) if i in gone]:
            STORY_OF.pop(k, None)


def archive_json(days):
    """The stories that changed in the last few days, one per line."""
    since = time.time() - days * 86400
    lines = [json.dumps(s, ensure_ascii=False, separators=(",", ":")) for s in sorted(list(ARCHIVE.values()), key=lambda s: s["id"])
             if s["changed"] >= since]
    return ("[" + ",\n".join(lines) + "]").encode()


def download_archive(url, timeout=12):
    request = urllib.request.Request(url, headers={"User-Agent": "WorldNews", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(100_000_000)
    if data[:2] == bytes([31, 139]):  # packed with gzip
        data = gzip.decompress(data)
    saved = json.loads(data)
    if not isinstance(saved, list):
        raise ValueError("not a list of stories")
    return saved


def read_archive():
    """When the site starts: read the saved stories from GitHub, plus the newest ones from the copy that is still running."""
    if archive_read["done"]:
        return
    try:
        merge_archive(download_archive(ARCHIVE_URL))
        archive_read["done"] = True
    except urllib.error.HTTPError as e:
        archive_read["done"] = e.code == 404  # nothing has been saved yet
        print("Saved stories:", e)
    except Exception as e:
        print("Could not read the saved stories, will try again:", e)
    try:
        merge_archive(download_archive(SITE + "/api/archive"))
    except Exception as e:
        print("No running copy to read stories from:", e)
    print("Story pages:", len(ARCHIVE))


def save_archive(path):
    """Used by the GitHub job: add the site's newest stories to the saved file. It only adds, so a restart can't wipe it."""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            merge_archive(json.load(f))
    before = len(ARCHIVE)
    merge_archive(download_archive(SITE + "/api/archive", timeout=90))
    tidy_archive()
    with open(path, "wb") as f:
        f.write(archive_json(KEEP_DAYS * 2))
    print(f"Saved {len(ARCHIVE)} stories (there were {before})")


FONTS_URL = "https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,300..900&family=Schibsted+Grotesk:wght@400..800&family=IBM+Plex+Mono:wght@400;500&display=swap"


def load_fonts():
    """Google's list of font files, put inside the page so visitors don't wait for one more site before seeing it."""
    if not cache.get("fonts"):
        try:
            request = urllib.request.Request(FONTS_URL, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=10) as response:
                css = response.read(200_000).decode()
            if "@font-face" in css and "<" not in css:  # only use it if it really is a font list
                # The headline and text fonts are needed at once, so start loading them early.
                first = re.findall(r"/[*] latin [*]/[^}]*?'(?:Fraunces|Schibsted Grotesk)'[^}]*?url[(](https://fonts[.]gstatic[.]com/[^)]+)[)]", css)
                cache["fonts"] = "".join(f'<link rel="preload" as="font" type="font/woff2" href="{u}" crossorigin>\n' for u in first) + f"<style>{css}</style>"
        except Exception as e:
            print("Could not load the font list, linking to it instead:", e)


def font_link():
    return cache.get("fonts") or f'<link href="{html.escape(FONTS_URL)}" rel="stylesheet">'


def fill(text, code, path, nonce="", page=""):
    """Put one language's words and links into the page template. page="about" links to the other languages' About pages."""
    name, direction, feeds = LANGUAGES[code]
    t = T[code]
    links = "".join(f'<link rel="alternate" hreflang="{c}" href="{SITE}{lang_path(c)}{page}">\n' for c in LANGUAGES)
    links += f'<link rel="alternate" hreflang="x-default" href="{SITE}/{page}">'
    options = "".join(f'<option value="{c}" lang="{c}"{" selected" if c == code else ""}>{html.escape(v[0])}</option>'
                      for c, v in LANGUAGES.items())
    counter = ""
    if GOATCOUNTER:
        counter = (f'<script nonce="{nonce}" data-goatcounter="https://{GOATCOUNTER}.goatcounter.com/count" '
                   'async src="https://gc.zgo.at/count.js"></script>')
    text = (text.replace("__COUNTER__", counter).replace("__LANG__", code).replace("__DIR__", direction).replace("__CANON__", SITE + path)
            .replace("__ALTERNATES__", links).replace("__LANG_OPTIONS__", options)
            .replace("__LANG_CODES__", json.dumps(list(LANGUAGES)))
            .replace("__T_JSON__", json.dumps(t, ensure_ascii=False).replace("<", "\\u003c")).replace("__NONCE__", nonce)
            .replace("__SITE__", SITE).replace("__FONTS__", font_link()).replace("__ABOUT__", about_path(code)))
    return re.sub(r"__T_([a-z_]+?)__", lambda m: html.escape(t[m.group(1)].replace("{n}", str(len(feeds)))), text)


refresh_lock = threading.Lock()


def refresh_news():
    """Load all feeds and swap in the new stories. Only one refresh runs at a time."""
    if not refresh_lock.acquire(blocking=False):
        return
    try:
        print("Loading news from", len(ALL_FEEDS), "sources in", len(LANGUAGES), "languages...")
        with ThreadPoolExecutor(max_workers=25) as pool:
            pool.submit(read_archive)  # only does something the first time
            results = list(pool.map(lambda item: fetch_feed(item[1]), ALL_FEEDS))
        by_lang = {code: [] for code in LANGUAGES}
        for (code, _), feed_articles in zip(ALL_FEEDS, results):
            by_lang[code].extend(feed_articles)
        langs = {}
        load_fonts()
        for code, articles in by_lang.items():
            articles.sort(key=lambda a: a["time"], reverse=True)
            stories = group_stories(articles)
            remember(code, stories)
            story_heads[code] = story_head(code)
            data = json.dumps(stories, ensure_ascii=False, separators=(",", ":"))
            # The page carries the first stories inside it, so they show at once; it fetches the rest right after.
            # Shared stories further down come along too, for "Most covered today".
            shared = sorted((s for s in stories[FIRST_STORIES:] if s["also"]), key=lambda s: -len(s["also"]))[:10]
            keep = {id(s) for s in stories[:FIRST_STORIES] + shared}
            everyone = [v for s in stories for v in [s] + s["also"]]
            first = {"stories": [s for s in stories if id(s) in keep], "total": len(stories),
                     "regions": sorted({v["region"] for v in everyone}), "sources": len({v["source"] for v in everyone})}
            first = json.dumps(first, ensure_ascii=False, separators=(",", ":"))
            nonce = secrets.token_urlsafe(16)  # only scripts carrying this code may run on the page
            page = fill(PAGE, code, lang_path(code), nonce=nonce).replace("__NEWS_DATA__", first.replace("<", "\\u003c"))
            langs[code] = {"articles": stories, "json": data.encode(), "page": page.encode(), "nonce": nonce}
        tidy_archive()
        cache.update(langs=langs, articles=langs["en"]["articles"], time=time.time())
    finally:
        refresh_lock.release()


def get_news():
    if not cache["articles"]:
        refresh_news()  # the very first visit has to wait once
        while not cache["articles"] and refresh_lock.locked():
            time.sleep(0.2)  # another visitor's request is already loading it
    elif time.time() - cache["time"] > CACHE_SECONDS:
        # Old news is still fine to show: send it now and fetch fresh news in the background.
        threading.Thread(target=refresh_news, daemon=True).start()
    return cache["articles"]


PAGE = """<!doctype html>
<html lang="__LANG__" dir="__DIR__"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__T_title__</title>
<meta name="description" content="__T_description__">
<link rel="canonical" href="__CANON__">
__ALTERNATES__
<meta name="theme-color" content="#faf8f3" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#131312" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
__COUNTER__
<meta property="og:type" content="website">
<meta property="og:site_name" content="World News">
<meta property="og:title" content="__T_title__">
<meta property="og:description" content="__T_tagline__">
<meta property="og:url" content="__CANON__">
<meta property="og:image" content="__SITE__/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="__T_tagline__">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
__FONTS__
<style>
  :root {
    --paper:#faf8f3; --surface:#ffffff; --ink:#111111; --ink-2:#4a4a4a; --rule:#dedad0;
    --accent:#dc2626; --accent-ink:#ffffff; --chip:#f0ede4; --ink-3:#736b5f; --edge:#8f897d;
    --ease:cubic-bezier(0.22, 1, 0.36, 1);
    --serif:"Fraunces", Georgia, "Times New Roman", serif;
    --sans:"Schibsted Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif;
    --mono:"IBM Plex Mono", ui-monospace, "Cascadia Mono", Consolas, monospace;
  }
  /* Dark colors: used when the toggle says dark, or when the device prefers dark and no choice was made. */
  :root[data-theme="dark"] { --paper:#131312; --surface:#1b1b1a; --ink:#ece9e2; --ink-2:#a8a59d; --rule:#2e2d2a;
          --accent:#ff5a5f; --accent-ink:#131312; --chip:#24231f; --ink-3:#8f897f; --edge:#6b6760; color-scheme:dark; }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) { --paper:#131312; --surface:#1b1b1a; --ink:#ece9e2; --ink-2:#a8a59d; --rule:#2e2d2a;
            --accent:#ff5a5f; --accent-ink:#131312; --chip:#24231f; --ink-3:#8f897f; --edge:#6b6760; color-scheme:dark; }
  }
  .theme { display:inline-flex; align-items:center; justify-content:center; width:44px; height:44px; margin-block:-12px; margin-inline:0 -12px;
           border:0; border-radius:8px; background:transparent; color:var(--ink); cursor:pointer; touch-action:manipulation;
           transition:background-color 160ms var(--ease); }
  .theme:hover { background:var(--chip); }
  .theme svg { width:20px; height:20px; }
  .theme .sun { display:none; }
  .is-dark .theme .sun { display:block; }
  .is-dark .theme .moon { display:none; }
  .right { display:inline-flex; align-items:center; gap:16px; }
  .lang-pick { position:relative; display:inline-flex; align-items:center; }
  .lang-pick .globe { position:absolute; inset-inline-start:8px; width:15px; height:15px; pointer-events:none; color:var(--ink-2); }
  .lang-pick select { appearance:none; -webkit-appearance:none; min-height:32px; padding:0; padding-inline:30px 12px; border:1px solid var(--edge);
    border-radius:8px; background:transparent; color:var(--ink); font:500 13px var(--sans); cursor:pointer; }
  .lang-pick select:hover { border-color:var(--ink); }
  .lang-pick select:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .lang-pick option { background:var(--paper); color:var(--ink); }
  * { box-sizing:border-box; }
  html { -webkit-text-size-adjust:100%; scroll-padding-top:96px; }
  body { margin:0; min-height:100dvh; background:var(--paper); color:var(--ink);
         font:400 16px/1.6 var(--sans); }
  a { color:inherit; text-decoration:none; }
  :focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .wrap { max-width:1240px; margin:0 auto; padding:0 24px; }

  .wait .bar, .wait main, .wait footer { visibility:hidden; }

  /* Masthead */
  .masthead { border-bottom:1px solid var(--ink); }
  .dateline { display:flex; justify-content:space-between; gap:16px; padding:12px 0;
              font:500 13px var(--mono); color:var(--ink-2); border-bottom:1px solid var(--rule); }
  .edition { font:600 11px var(--sans); letter-spacing:.12em; text-transform:uppercase; color:var(--ink-2); }
  .dot { width:8px; height:8px; border-radius:50%; background:var(--accent); }
  h1 { font-family:var(--serif); font-weight:900; font-size:clamp(48px, 9vw, 112px); line-height:.95;
       font-variation-settings:"opsz" 144; letter-spacing:-0.03em; word-spacing:.06em; text-align:center; margin:24px 0 8px; }
  .tagline { text-align:center; margin:0 0 20px; color:var(--ink-2); font:300 20px/1.4 var(--serif); font-variation-settings:"opsz" 24; }

  /* Sticky filter bar */
  .bar { position:sticky; top:0; z-index:5; background:var(--paper);
         border-bottom:1px solid var(--rule); }
  .bar .wrap { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding-top:12px; padding-bottom:12px; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; flex:1 1 auto; }
  .chip { min-height:44px; padding:0 12px; border:1px solid var(--edge); background:transparent; color:var(--ink);
          font:500 15px var(--sans); border-radius:8px; cursor:pointer; touch-action:manipulation;
          transition:background-color 160ms var(--ease), color 160ms var(--ease), border-color 160ms var(--ease); }
  .chip:hover { background:var(--chip); }
  .chip[aria-pressed="true"] { font-weight:700; background:var(--accent); border-color:var(--accent); color:var(--accent-ink); }
  .search { position:relative; flex:1 1 220px; min-width:200px; max-width:320px; }
  .search label { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  .search svg { position:absolute; inset-inline-start:12px; top:50%; transform:translateY(-50%); width:18px; height:18px;
                color:var(--ink-2); pointer-events:none; }
  .search input { width:100%; min-height:44px; padding:0; padding-inline:40px 16px; border:1px solid var(--edge);
                  border-radius:10px; background:var(--surface); color:var(--ink); font:400 16px var(--sans); }
  .search input::placeholder { color:var(--ink-3); }

  .toolbar { display:flex; align-items:center; justify-content:space-between; gap:16px; padding:16px 0 0; }
  .status { font:400 13px var(--mono); color:var(--ink-3); font-variant-numeric:tabular-nums; }
  .src-btn, .small-btn { display:inline-flex; align-items:center; gap:8px; min-height:44px; padding:0 16px; flex:none;
            border:1px solid var(--edge); border-radius:8px; background:transparent; color:var(--ink);
            font:500 15px var(--sans); white-space:nowrap; cursor:pointer; touch-action:manipulation;
            transition:background-color 160ms var(--ease); }
  .src-btn:hover, .src-btn[aria-expanded="true"], .small-btn:hover { background:var(--chip); }
  .src-btn svg { width:16px; height:16px; color:var(--ink-3); transition:transform 160ms var(--ease); }
  .src-btn[aria-expanded="true"] svg { transform:rotate(180deg); }
  .src-btn .count { color:var(--accent); }
  .small-btn { min-height:36px; padding:0 12px; font-size:14px; }
  .src-panel { margin-top:12px; padding:20px; border:1px solid var(--rule); border-radius:12px; background:var(--surface); }
  .src-head { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px 16px;
              margin-bottom:16px; font-size:14px; color:var(--ink-3); }
  .src-actions { display:flex; gap:8px; }
  .src-groups { display:grid; grid-template-columns:repeat(auto-fill, minmax(240px, 1fr)); gap:20px 32px; }
  .src-group { border:0; margin:0; padding:0; min-width:0; }
  .src-group legend { padding:0; margin-bottom:4px; font-size:14px; font-weight:700; color:var(--ink); }
  .src { display:flex; align-items:center; gap:12px; min-height:40px; font-size:15px; cursor:pointer; }
  .src input { width:18px; height:18px; margin:0; flex:none; accent-color:var(--accent); cursor:pointer; }
  .src .n { margin-inline-start:auto; font:400 13px var(--mono); color:var(--ink-3); font-variant-numeric:tabular-nums; }

  /* Most covered today: the stories the most newsrooms report, in one row (it scrolls sideways when narrow) */
  .top { margin-top:20px; padding:14px 0 8px; border-top:1px solid var(--ink); border-bottom:1px solid var(--rule); }
  .top > h2 { margin:0 0 14px; font:700 16px var(--sans); }
  .top ol { list-style:none; margin:0; padding:0 0 12px; display:grid; grid-auto-flow:column; grid-auto-columns:minmax(200px, 1fr);
            overflow-x:auto; overscroll-behavior-x:contain; scroll-snap-type:x proximity; }
  .top li { display:flex; flex-direction:column; align-items:flex-start; padding-inline:16px; scroll-snap-align:start;
            border-inline-start:1px solid var(--rule); }
  .top li:first-child { padding-inline-start:0; border-inline-start:0; }
  .top li:last-child { padding-inline-end:0; }
  .top h3 { margin:0 0 8px; font-size:19px; line-height:1.22; overflow-wrap:anywhere;
            display:-webkit-box; -webkit-line-clamp:4; -webkit-box-orient:vertical; overflow:hidden; }
  .top .kicker b { font-size:13px; }
  .top .compare-btn { margin:auto 2px 3px; }
  .top .kicker { margin-bottom:12px; }

  /* Lead story */
  .lead { display:grid; grid-template-columns:1.4fr 1fr; gap:32px; padding:24px 0 32px;
          border-bottom:1px solid var(--ink); }
  .lead .pic { aspect-ratio:16/10; }
  .lead:has(> a:empty) { grid-template-columns:1fr; }  /* its picture was removed: no empty gap */
  .lead:has(> a:empty) > a { display:none; }
  .lead:has(> a:empty) h2 { max-width:24ch; }
  .lead h2 { font-weight:700; font-size:clamp(34px, 3.8vw, 52px); line-height:1.04; margin:12px 0 16px; letter-spacing:-0.025em; text-wrap:balance; }
  .lead h2.long { font-size:clamp(28px, 2.8vw, 38px); line-height:1.1; letter-spacing:-0.015em; }
  .lead p { font-size:18px; line-height:1.55; color:var(--ink-2); max-width:60ch; }

  /* Grid */
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(280px, 1fr));
          gap:0 32px; padding:8px 0 32px; }
  .story { padding:24px 0; border-bottom:1px solid var(--rule); }
  .story a, .lead a { display:block; cursor:pointer; }
  .pic { width:100%; aspect-ratio:16/9; overflow:hidden; background:var(--chip); margin-bottom:16px; }
  .pic img { width:100%; height:100%; object-fit:cover; display:block; }
  .kicker { font:400 12px/1.5 var(--mono); color:var(--ink-3); }
  .kicker b { font:700 14px var(--sans); color:var(--ink); }
  .kicker .dot { display:inline-block; width:6px; height:6px; margin:0 0 2px; margin-inline-end:8px; vertical-align:middle; }
  h2, h3 { font-family:var(--serif); font-weight:600; color:var(--ink); }
  h3 { font-weight:500; font-size:24px; line-height:1.18; margin:8px 0; letter-spacing:-0.01em; text-wrap:balance; }
  a:hover h2, a:hover h3 { text-decoration:underline; text-decoration-thickness:2px; text-underline-offset:4px; }
  .story p { margin:0; color:var(--ink-2); font-size:16px; line-height:1.5;
             display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }

  .also { margin-top:12px; font-size:14px; line-height:1.5; color:var(--ink-3); }
  .also a { color:var(--ink); font-weight:500; text-decoration:underline; text-decoration-color:var(--edge);
            text-underline-offset:3px; transition:text-decoration-color 160ms var(--ease); }
  .also a:hover { text-decoration-color:var(--ink); }
  .story .also a, .lead .also a { display:inline; }
  .compare-btn { display:block; margin-top:8px; padding:6px 12px; min-height:36px; border:1px solid var(--edge); border-radius:8px;
    background:transparent; color:var(--ink); font:500 14px var(--sans); cursor:pointer; transition:background .2s var(--ease), border-color .2s var(--ease); }
  .compare-btn:hover { background:var(--chip); border-color:var(--ink); }
  .compare-btn:focus-visible, .cmp button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .cmp { width:min(760px, calc(100% - 32px)); max-height:min(86vh, 900px); padding:0; border:1px solid var(--rule); border-radius:16px;
    background:var(--paper); color:var(--ink); overflow:auto; overscroll-behavior:contain; }
  .cmp::backdrop { background:rgba(10,10,10,.55); }
  .cmp[open] { animation:cmpIn .25s var(--ease); }
  @keyframes cmpIn { from { opacity:0; transform:translateY(12px); } to { opacity:1; transform:none; } }
  .cmp-head { position:sticky; top:0; z-index:1; display:flex; justify-content:space-between; align-items:flex-start; gap:16px;
    padding:24px 28px 16px; background:var(--paper); border-bottom:1px solid var(--ink); }
  .cmp-head h2 { margin:0; font:700 clamp(24px, 4vw, 32px)/1.1 var(--serif); letter-spacing:-0.01em; }
  .cmp-meta { margin-top:6px; font:400 13px var(--mono); color:var(--ink-3); }
  .cmp-actions { display:flex; gap:8px; flex-shrink:0; }
  .cmp-list { list-style:none; margin:0; padding:0 28px 12px; }
  .cmp-row { padding:20px 0; border-bottom:1px solid var(--rule); }
  .cmp-row:last-child { border-bottom:0; }
  .cmp-row a { color:inherit; text-decoration:none; }
  .cmp-row h3 { margin:6px 0 0; font:500 22px/1.25 var(--serif); }
  .cmp-row a:hover h3 { text-decoration:underline; text-decoration-thickness:1px; text-underline-offset:4px; }
  .cmp-row p { margin:8px 0 0; color:var(--ink-2); font-size:15px; line-height:1.5; }
  .kicker time { white-space:nowrap; }
  .first { display:inline-block; white-space:nowrap; margin-inline-start:8px; padding:2px 8px; border-radius:6px; background:var(--accent); color:#fff;
    font:700 11px var(--sans); letter-spacing:.04em; text-transform:uppercase; }
  .is-dark .first { color:#131312; }  /* dark text reads better on the brighter dark-mode red */
  .more-wrap { display:flex; justify-content:center; padding:0 0 64px; }
  .more { padding:0 24px; }
  .foot { display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px 24px; }
  .foot a, .about a { color:var(--ink); text-decoration:underline; text-decoration-color:var(--edge); text-underline-offset:3px; }
  .foot a:hover, .about a:hover { text-decoration-color:var(--ink); }
  .about-top { display:flex; justify-content:space-between; align-items:center; padding-block:16px; border-bottom:1px solid var(--ink); }
  .about-top .name { font:900 28px var(--serif); letter-spacing:-0.02em; text-decoration:none; }
  .about { max-width:720px; padding:48px 0 64px; }
  .about h1 { text-align:start; font-size:clamp(40px, 6vw, 64px); margin:0 0 16px; }
  .about .lede { font:300 22px/1.45 var(--serif); color:var(--ink-2); margin:0 0 40px; }
  .about h2 { font-size:28px; font-weight:600; margin:40px 0 12px; }
  .about li { margin:8px 0; }
  .about .regions { display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:24px 32px; }
  .about .others { columns:200px 3; column-gap:32px; }  /* fills the columns evenly, however long each list is */
  .about .others > div { break-inside:avoid; margin-bottom:24px; }
  .about .others h3, .about .regions h3 { font:700 14px var(--sans); margin:0 0 4px; }
  .about .others ul, .about .regions ul { list-style:none; padding:0; margin:0; }
  .about .others li, .about .regions li { margin:4px 0; }
  .story-page { max-width:760px; margin:0 auto; padding:40px 0 64px; }
  .story-page h1 { text-align:start; font-weight:700; font-size:clamp(32px, 5vw, 52px); line-height:1.06; letter-spacing:-0.025em;
    word-spacing:normal; margin:0 0 16px; text-wrap:balance; overflow-wrap:anywhere; }
  .story-page .what { margin:0 0 12px; font:700 16px var(--sans); }
  .story-bar { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px 16px; margin-bottom:24px; }
  .story-bar .cmp-meta { margin:0; }
  .story-page figure { margin:0 0 8px; }
  .story-page figure .pic { margin:0 0 8px; }
  .story-page figcaption { font:400 12px var(--mono); color:var(--ink-3); }
  .story-page .cmp-list { padding:0; border-top:1px solid var(--ink); }
  .story-page .cmp-row h2 { margin:6px 0 0; font:500 24px/1.22 var(--serif); letter-spacing:-0.01em; overflow-wrap:anywhere; }
  .more-stories { margin-top:24px; padding-top:20px; border-top:1px solid var(--ink); }
  .more-stories > h2 { margin:0 0 4px; font:700 16px var(--sans); }
  .more-stories ol { list-style:none; margin:0 0 24px; padding:0; }
  .more-stories li { padding:14px 0; border-bottom:1px solid var(--rule); }
  .more-stories h3 { margin:0 0 4px; font-size:19px; line-height:1.25; }
  .empty { grid-column:1/-1; text-align:center; color:var(--ink-2); padding:64px 0; }
  .skel { height:220px; margin:24px 0; background:var(--chip); }
  .fade { animation:in 400ms var(--ease) both; }
  @keyframes in { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }

  footer { border-top:1px solid var(--ink); padding:24px 0 40px; font-size:14px; color:var(--ink-2); }

  @media (max-width: 640px) {
    .tagline { font-size:17px; }
    .src { min-height:44px; }
    .src-panel { padding:16px; }
    .cmp { width:100%; max-width:none; max-height:92vh; margin:auto 0 0; border-radius:16px 16px 0 0; }
    .cmp-head { flex-direction:column; padding:20px 16px 12px; }
    .cmp-list { padding:0 16px 24px; }
    .cmp-row h3 { font-size:19px; }
    .top ol { grid-auto-columns:72%; }
    .top .compare-btn { min-height:44px; }
    .bar { position:static; }
    html { scroll-padding-top:0; }
    .edition { display:none; }
    .chip { padding:0 14px; }
    h3 { font-size:22px; }
  }
  @media (max-width: 860px) {
    .lead { grid-template-columns:1fr; gap:16px; }
    .wrap { padding:0 16px; }
    .search { flex:1 1 100%; max-width:none; }
  }
  .to-top { position:fixed; inset-inline-end:24px; bottom:24px; z-index:6; width:48px; height:48px; border-radius:12px;
            display:flex; align-items:center; justify-content:center; border:1px solid var(--edge);
            background:var(--surface); color:var(--ink); cursor:pointer; touch-action:manipulation;
            box-shadow:0 8px 24px rgba(0,0,0,.08); opacity:0; visibility:hidden; transform:translateY(8px);
            transition:opacity 180ms var(--ease), transform 180ms var(--ease), visibility 180ms, background-color 160ms var(--ease); }
  .is-dark .to-top { box-shadow:none; }
  .to-top.show { opacity:1; visibility:visible; transform:none; }
  .to-top:hover { background:var(--chip); }
  .to-top svg { width:22px; height:22px; }
  @media (max-width: 640px) { .to-top { inset-inline-end:16px; bottom:16px; } }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation:none !important; transition:none !important; }
  }
</style>
<script nonce="__NONCE__">
  // Use the light/dark choice saved last time (before the page draws, so it doesn't flash).
  try { const t = localStorage.getItem("theme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; } catch (e) {}
  // Language: on the front page, go to the language picked before, or else the browser's language if the site has it.
  try {
    const codes = __LANG_CODES__;
    if (location.pathname === "/" && location.hash.indexOf("#compare-") !== 0) {
      let want = localStorage.getItem("lang");
      if (!want) want = (navigator.languages || [navigator.language]).map(l => String(l).slice(0, 2).toLowerCase()).find(l => codes.indexOf(l) >= 0);
      if (want && want !== "en" && codes.indexOf(want) >= 0) location.replace("/" + want + "/");
    }
  } catch (e) {}
</script>
</head>
<body>
<header class="masthead"><div class="wrap">
  <div class="dateline"><span id="today"></span><span class="right">
    <span class="edition">__T_edition__</span>
    <span class="lang-pick">
      <svg class="globe" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>
      <select id="lang" aria-label="__T_lang_label__">__LANG_OPTIONS__</select>
    </span>
    <button class="theme" id="theme" type="button" aria-label="Switch to dark mode">
      <svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
      <svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
    </button>
  </span></div>
  <h1>World News</h1>
  <p class="tagline">__T_tagline__</p>
</div></header>

<script nonce="__NONCE__">
  // Keep the unfinished parts invisible until the stories are drawn, so nothing jumps around (5 seconds at most).
  document.documentElement.classList.add("wait");
  setTimeout(() => document.documentElement.classList.remove("wait"), 5000);
</script>
<nav class="bar" aria-label="__T_filter_label__"><div class="wrap">
  <div class="chips" id="chips"></div>
  <div class="search">
    <label for="q">__T_search_label__</label>
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
    <input id="q" type="search" placeholder="__T_search_ph__" autocomplete="off">
  </div>
</div></nav>

<main class="wrap">
  <div class="toolbar">
    <div class="status" id="status" aria-live="polite">__T_loading__</div>
    <button class="src-btn" id="srcBtn" type="button" aria-expanded="false" aria-controls="srcPanel">__T_sources__<span class="count" id="srcCount"></span>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
    </button>
  </div>
  <div class="src-panel" id="srcPanel" hidden>
    <div class="src-head"><span>__T_src_help__</span>
      <span class="src-actions"><button class="small-btn" id="srcAll" type="button">__T_show_all__</button><button class="small-btn" id="srcNone" type="button">__T_hide_all__</button></span></div>
    <div class="src-groups" id="srcList"></div>
  </div>
  <section class="top" id="top" aria-labelledby="topTitle" hidden><h2 id="topTitle">__T_top__</h2><ol id="topList"></ol></section>
  <section id="lead"></section>
  <section class="grid" id="list"><div class="skel"></div><div class="skel"></div><div class="skel"></div></section>
  <div class="more-wrap"><button class="src-btn more" id="more" type="button" hidden>Show more stories</button></div>
</main>

<button class="to-top" id="toTop" type="button" aria-label="__T_back_top__" title="__T_back_top__">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
</button>

<dialog class="cmp" id="compare" aria-labelledby="cmpTitle">
  <div class="cmp-head">
    <div>
      <h2 id="cmpTitle">__T_cmp_title__</h2>
      <div class="cmp-meta" id="cmpMeta"></div>
    </div>
    <div class="cmp-actions">
      <button class="src-btn" id="cmpCopy" type="button">__T_copy_link__</button>
      <button class="src-btn cmp-x" id="cmpClose" type="button" aria-label="__T_close__">__T_close__</button>
    </div>
  </div>
  <ol class="cmp-list" id="cmpList"></ol>
</dialog>

<footer><div class="wrap foot">__T_footer__<a href="__ABOUT__">__T_about__</a></div></footer>

<script nonce="__NONCE__">window.LANG = "__LANG__"; window.T = __T_JSON__;</script>
<script nonce="__NONCE__">window.NEWS = __NEWS_DATA__;</script>
<script nonce="__NONCE__">
// The site's words in the chosen language (window.T), with {name} spots filled in.
function fmt(text, values) { return String(text).replace(/[{]([a-z]+)[}]/g, (m, k) => values[k]); }
function regionName(r) { return T.regions[r] || r; }
document.getElementById("lang").addEventListener("change", e => {
  const code = e.target.value;
  try { localStorage.setItem("lang", code); } catch (err) {}
  location.href = code === "en" ? "/" : "/" + code + "/";
});

// Light/dark toggle: remembers the choice; without one, follows the device setting.
const root = document.documentElement, themeBtn = document.getElementById("theme");
const deviceDark = window.matchMedia("(prefers-color-scheme: dark)");
function showTheme() {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : deviceDark.matches;
  root.classList.toggle("is-dark", dark);
  themeBtn.setAttribute("aria-label", dark ? T.to_light : T.to_dark);
  themeBtn.title = dark ? T.light : T.dark;
}
themeBtn.addEventListener("click", () => {
  root.dataset.theme = root.classList.contains("is-dark") ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
  showTheme();
});
deviceDark.addEventListener("change", showTheme);
showTheme();

// Back to top: appears after you scroll down; takes you to the top and puts keyboard focus on the filters.
const toTop = document.getElementById("toTop");
window.addEventListener("scroll", () => toTop.classList.toggle("show", window.scrollY > 600), { passive: true });
toTop.addEventListener("click", () => {
  window.scrollTo(0, 0);  // instant, like the region buttons (smooth scrolling sometimes didn't run)
  document.querySelector('.chip[aria-pressed="true"]').focus({ preventScroll: true });
});

// Source filter: people can hide newsrooms they don't want. The hidden list is saved in this browser.
let hidden = new Set();
try { hidden = new Set(JSON.parse(localStorage.getItem("hiddenSources") || "[]")); } catch (e) {}
const srcBtn = document.getElementById("srcBtn"), srcPanel = document.getElementById("srcPanel"), srcList = document.getElementById("srcList");
function saveHidden() { try { localStorage.setItem("hiddenSources", JSON.stringify([...hidden])); } catch (e) {} }
function drawSources() {
  const groups = {};
  everything().forEach(a => { const g = groups[a.region] = groups[a.region] || {}; g[a.source] = (g[a.source] || 0) + 1; });
  srcList.innerHTML = REGIONS.filter(r => groups[r]).map(r =>
    '<fieldset class="src-group"><legend>' + esc(regionName(r)) + '</legend>' + Object.keys(groups[r]).sort().map(s =>
      '<label class="src"><input type="checkbox" value="' + esc(s) + '"' + (hidden.has(s) ? "" : " checked") + '>' +
      '<span>' + esc(s) + '</span><span class="n">' + groups[r][s] + '</span></label>').join("") + '</fieldset>').join("");
  showCount();
  drawChips();
}
function showCount() {
  srcList.querySelectorAll("input").forEach(c => { c.checked = !hidden.has(c.value); });
  const off = [...new Set(everything().map(a => a.source))].filter(s => hidden.has(s)).length;
  document.getElementById("srcCount").textContent = off ? " · " + fmt(T.hidden, { n: off }) : "";
}
function openSources(open) {
  srcPanel.hidden = !open;
  srcBtn.setAttribute("aria-expanded", String(open));
}
srcBtn.addEventListener("click", () => openSources(srcPanel.hidden));
srcPanel.addEventListener("keydown", e => { if (e.key === "Escape") { openSources(false); srcBtn.focus(); } });
srcList.addEventListener("change", e => {
  if (e.target.checked) hidden.delete(e.target.value); else hidden.add(e.target.value);
  saveHidden(); showCount(); limit = PAGE_SIZE; draw();
});
document.getElementById("srcAll").addEventListener("click", () => { hidden.clear(); saveHidden(); showCount(); limit = PAGE_SIZE; draw(); });
document.getElementById("srcNone").addEventListener("click", () => {
  everything().forEach(a => hidden.add(a.source)); saveHidden(); showCount(); limit = PAGE_SIZE; draw();
});

const REGIONS =["All","Global","Europe","North America","South America","Africa","Middle East","Asia","Oceania"];
let news = [], region = "All", search = "", timer;
let first = window.NEWS || null;  // the first stories, sent inside the page; null once all stories are loaded
// Each story can carry other newsrooms' versions of the same event in "also".
function everything() { return news.flatMap(s => [s].concat(s.also || [])); }
// Pick the version to show: skip hidden newsrooms, match the region and the search words.
function pick(story, words) {
  const versions = [story].concat(story.also || []).filter(m => !hidden.has(m.source));
  const inRegion = region === "All" ? versions : versions.filter(m => m.region === region);
  if (!inRegion.length) return null;
  if (words && !versions.some(m => (m.title + " " + m.summary + " " + m.source).toLowerCase().includes(words))) return null;
  const lead = inRegion[0];
  return Object.assign({}, lead, { others: versions.filter(m => m !== lead), key: story.link });
}
function alsoLine(a) {
  if (!a.others.length) return "";
  const links = a.others.slice(0, 4).map(m =>
    '<a href="' + esc(m.link) + '" target="_blank" rel="noopener" title="' + esc(m.title) + '">' + esc(m.source) + '</a>');
  const extra = a.others.length - links.length;
  if (extra > 0) links.push(fmt(T.more_n, { n: extra }));
  const list = new Intl.ListFormat(LANG, { type: "conjunction" }).format(links);  // "A, B and C" in each language
  return '<div class="also">' + fmt(T.also, { list: list }) +
    '<button class="compare-btn" type="button" data-key="' + esc(a.key) + '">' + esc(fmt(T.compare, { n: a.others.length + 1 })) + '</button></div>';
}

// --- Compare: every newsroom's headline for one story, side by side ---
const cmp = document.getElementById("compare");
const HOME = LANG === "en" ? "/" : "/" + LANG + "/";
function storyId(link) {  // the id in older share links (/#compare-abc12); new ones go to the story's own page
  let h = 5381;
  for (let i = 0; i < link.length; i++) h = (h * 33 + link.charCodeAt(i)) % 2147483647;
  return h.toString(36);
}
function openCompare(story, opener) {
  const versions = [story].concat(story.also || []).filter(m => !hidden.has(m.source))
    .sort((a, b) => (a.time || 0) - (b.time || 0));
  if (versions.length < 2) return;
  const regions = new Set(versions.map(m => m.region));
  document.getElementById("cmpMeta").textContent =
    fmt(regions.size === 1 ? T.cmp_meta_one : T.cmp_meta, { n: versions.length, r: regions.size });
  document.getElementById("cmpList").innerHTML = versions.map((m, i) =>
    '<li class="cmp-row">' +
      '<div class="kicker"><b>' + esc(m.source) + '</b> · ' + esc(regionName(m.region)) + ' · ' + ago(m.time) +
        (i === 0 ? '<span class="first">' + esc(T.first) + '</span>' : '') + '</div>' +
      '<a href="' + esc(m.link) + '" target="_blank" rel="noopener"><h3>' + esc(m.title) + '</h3></a>' +
      (m.summary ? '<p>' + esc(m.summary) + '</p>' : '') +
    '</li>').join("");
  document.getElementById("cmpCopy").textContent = T.copy_link;
  // The address becomes the story's own page, so copying it from the address bar works too.
  cmp.dataset.url = HOME + (story.id ? "story/" + story.id : "#compare-" + storyId(story.link));
  history.replaceState(null, "", cmp.dataset.url);
  cmp.opener = opener || null;
  if (!cmp.open) cmp.showModal();
  cmp.scrollTop = 0;
}
document.addEventListener("click", e => {
  const b = e.target.closest(".compare-btn"); if (!b) return;
  const story = news.find(s => s.link === b.dataset.key);
  if (story) openCompare(story, b);
});
document.getElementById("cmpClose").addEventListener("click", () => cmp.close());
cmp.addEventListener("click", e => { if (e.target === cmp) cmp.close(); });  // a click outside the box closes it
cmp.addEventListener("close", () => {
  history.replaceState(null, "", HOME);
  if (cmp.opener && document.contains(cmp.opener)) cmp.opener.focus();
});
document.getElementById("cmpCopy").addEventListener("click", async e => {
  const url = location.origin + cmp.dataset.url;
  try { await navigator.clipboard.writeText(url); e.target.textContent = T.link_copied; }
  catch (err) { prompt(T.copy_prompt, url); }
});
function openFromLink() {  // a shared link like /#compare-abc12 opens that comparison
  const m = location.hash.match(/^#compare-([a-z0-9]+)$/);
  if (!m) return;
  const story = news.find(s => storyId(s.link) === m[1]);
  if (story) openCompare(story); else history.replaceState(null, "", location.pathname + location.search);
}
window.addEventListener("hashchange", openFromLink);  // a compare link opened while the site is already showing

function esc(s) { return String(s || "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
// Dates and "2 h ago" in each language. If the browser doesn't know the language, the site's own words are used.
const KNOWN = Intl.DateTimeFormat.supportedLocalesOf([LANG]).length > 0 && Intl.RelativeTimeFormat.supportedLocalesOf([LANG]).length > 0;
const RTF = new Intl.RelativeTimeFormat(LANG, { numeric: "always", style: "short" });
function rel(n, unit) {
  if (!KNOWN && T["ago_" + unit]) return fmt(T["ago_" + unit], { n: n });
  return RTF.format(-n, unit);
}
function longDate(d) {
  if (!KNOWN && T.days) return T.days.split("|")[d.getDay()] + ", " + d.getDate() + " " + T.months.split("|")[d.getMonth()] + " " + d.getFullYear();
  return d.toLocaleDateString(LANG, { weekday:"long", year:"numeric", month:"long", day:"numeric" });
}
function clock(d) {
  if (!KNOWN) return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  return d.toLocaleTimeString(LANG, { hour:"2-digit", minute:"2-digit" });
}
let now = Date.now() / 1000;  // stays the same while the page loads, so a ticking minute doesn't redraw everything
function ago(t) {
  if (!t) return "";
  const m = Math.round((now - t) / 60);
  if (m < 60) return rel(Math.max(m, 1), "minute");
  if (m < 1440) return rel(Math.round(m/60), "hour");
  return rel(Math.round(m/1440), "day");
}
function pic(a, minWidth) {
  if (!a.image || a.image.indexOf("https://") !== 0) return "";
  // Hide pictures that fail to load or are too small to look sharp.
  return '<div class="pic"><img src="' + esc(a.image) + '" alt="" width="640" height="360"' +
    (minWidth ? ' fetchpriority="high"' : ' loading="lazy"') + ' decoding="async" referrerpolicy="no-referrer"' +
    ' data-min="' + (minWidth || 300) + '"></div>';
}
// Pictures that fail, or are too small to look sharp, are removed (listening here instead of inside each picture).
document.addEventListener("load", e => {
  const img = e.target;
  if (img.tagName === "IMG" && img.dataset.min && img.naturalWidth < Number(img.dataset.min)) img.parentNode.remove();
}, true);
document.addEventListener("error", e => {
  const img = e.target;
  if (img.tagName === "IMG" && img.dataset.min && img.parentNode) img.parentNode.remove();
}, true);
function kicker(a) {
  const fresh = a.time && now - a.time < 3600;  // the red live dot marks stories from the last hour
  return '<div class="kicker">' + (fresh ? '<span class="dot" aria-hidden="true"></span>' : '') +
    '<b>' + esc(a.source) + '</b> · ' + esc(regionName(a.region)) + ' · ' + ago(a.time) + '</div>';
}

document.getElementById("today").textContent =
  longDate(new Date());

const chips = document.getElementById("chips");
function drawChips() {  // only regions that have stories in this language get a button
  const have = new Set(first ? first.regions : everything().map(a => a.region));
  chips.innerHTML = REGIONS.filter(r => r === "All" || have.has(r) || r === region).map(r =>
    '<button class="chip" type="button" data-r="' + r + '" aria-pressed="' + (r === region) + '">' + esc(regionName(r)) + '</button>').join("");
}
drawChips();
chips.addEventListener("click", e => {
  const b = e.target.closest(".chip"); if (!b) return;
  region = b.dataset.r;
  chips.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-pressed", String(c.dataset.r === region)));
  limit = PAGE_SIZE; draw();
  // Jump back to the top so the first stories of the chosen region are what you see.
  window.scrollTo(0, 0);
});
document.getElementById("q").addEventListener("input", e => {
  clearTimeout(timer); timer = setTimeout(() => { search = e.target.value; limit = PAGE_SIZE; draw(); }, 150);
});

// Show the stories in parts: the first PAGE_SIZE, then more each time "Show more stories" is pressed.
const PAGE_SIZE = 90;
let limit = PAGE_SIZE, rest = [];
const moreBtn = document.getElementById("more");
function card(a, i) {
  return '<article class="story fade" style="animation-delay:' + Math.min(i, 6) * 40 + 'ms"><a href="' + esc(a.link) + '" target="_blank" rel="noopener">' +
    pic(a) + kicker(a) + '<h3>' + esc(a.title) + '</h3><p>' + esc(a.summary) + '</p></a>' + alsoLine(a) + '</article>';
}
function showMoreButton() {
  const left = rest.length - limit;
  moreBtn.hidden = left <= 0;
  moreBtn.textContent = fmt(T.show_more, { n: left });
}
moreBtn.addEventListener("click", () => {
  const start = limit;
  limit += PAGE_SIZE;
  const list = document.getElementById("list");
  list.insertAdjacentHTML("beforeend", rest.slice(start, limit).map(card).join(""));
  list.drawn = null;
  // Keyboard users continue from the first new story.
  const first = list.children[start];
  if (first) first.querySelector("a").focus({ preventScroll: true });
  showMoreButton();
});

// Most covered today: the 5 stories from the last 24 hours that the most newsrooms report.
// Only on the full front page, and only when at least 3 stories are shared by 2 or more newsrooms.
function drawTop(words) {
  const dayAgo = Date.now()/1000 - 86400;
  const newest = a => Math.max(a.time || 0, ...a.others.map(m => m.time || 0));
  const top = region !== "All" || words ? [] : news.map(story => pick(story, ""))
    .filter(a => a && a.others.length && newest(a) > dayAgo)
    .sort((a, b) => b.others.length - a.others.length || newest(b) - newest(a)).slice(0, 5);
  document.getElementById("top").hidden = top.length < 3;
  document.getElementById("topList").innerHTML = top.map(a =>
    '<li><a href="' + esc(a.link) + '" target="_blank" rel="noopener"><h3>' + esc(a.title) + '</h3></a>' +
    '<div class="kicker"><b>' + esc(a.source) + '</b> · ' + ago(a.time) + '</div>' +
    '<button class="compare-btn" type="button" data-key="' + esc(a.key) + '">' + esc(fmt(T.compare, { n: a.others.length + 1 })) + '</button></li>').join("");
}

// Only touch the page when something really changed, so pictures don't reload and nothing blinks.
function setHTML(id, markup) {
  const box = document.getElementById(id);
  if (box.drawn === markup) return;
  box.drawn = markup;
  box.innerHTML = markup;
}

function draw() {
  const words = search.trim().toLowerCase();
  drawTop(words);
  const shown = news.map(story => pick(story, words)).filter(Boolean);
  // The big top story needs a sharp picture, so skip sites known to send small ones.
  const leadIdx = shown.findIndex(a => a.image && !/mercopress|japantimes|guim/.test(a.image));
  const lead = leadIdx >= 0 ? shown[leadIdx] : null;
  rest = shown.filter((a, i) => i !== leadIdx);

  setHTML("lead", lead ?
    '<article class="lead fade"><a href="' + esc(lead.link) + '" target="_blank" rel="noopener">' + pic(lead, 600) + '</a>' +
    '<div>' + kicker(lead) + '<a href="' + esc(lead.link) + '" target="_blank" rel="noopener"><h2' + (lead.title.length > 90 ? ' class="long"' : '') + '>' + esc(lead.title) + '</h2></a>' +
    '<p>' + esc(lead.summary) + '</p>' + alsoLine(lead) + '</div></article>' : "");

  setHTML("list", rest.length ? rest.slice(0, limit).map(card).join("")
    : (lead ? "" : '<div class="empty">' + esc(T.empty) + '</div>'));

  const all = [...new Set(everything().map(a => a.source))], off = all.filter(s => hidden.has(s)).length;
  const coming = first ? first.total - news.length : 0, sources = first ? first.sources : all.length;
  document.getElementById("status").textContent = fmt(T.status, {
    shown: shown.length + coming, total: news.length + coming, sources: off ? fmt(T.part, { a: sources - off, b: sources }) : sources,
    time: clock(new Date()) });
  showMoreButton();
}

async function load() {
  try {
    const res = await fetch("/api/news?lang=" + LANG);
    news = await res.json();
    first = null;
    if (Date.now() / 1000 - now > 60) now = Date.now() / 1000;
    drawSources();
    draw();
  } catch (e) {
    if (!news.length) document.getElementById("status").textContent = T.load_error;
    setTimeout(load, 15000);
  }
}
// The first stories come inside the page, so draw them at once, then fetch the rest. After that, check for fresh news every 10 minutes.
if (first && first.stories.length) { news = first.stories; drawSources(); draw(); } else first = null;
root.classList.remove("wait");
load().then(openFromLink);
setInterval(load, 10 * 60 * 1000);
</script>
</body></html>"""


# Small files: the tab icon, the share picture, and files that help search engines.
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def static_file(name, content_type):
    with open(os.path.join(STATIC_DIR, name), "rb") as f:
        return f.read(), content_type


FILES = {
    "/favicon.svg": static_file("favicon.svg", "image/svg+xml"),
    "/favicon.ico": static_file("apple-touch-icon.png", "image/png"),  # older browsers ask for this name
    "/apple-touch-icon.png": static_file("apple-touch-icon.png", "image/png"),
    "/icon-512.png": static_file("icon-512.png", "image/png"),
    "/og.png": static_file("og.png", "image/png"),
    # Proves to Google Search Console that the site is ours. Keep it, or Google stops showing the reports.
    "/googlea29c420e36802d51.html": (b"google-site-verification: googlea29c420e36802d51.html", "text/html; charset=utf-8"),
    "/robots.txt": (f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n".encode(), "text/plain; charset=utf-8"),
    "/sitemap.xml": (f'''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{"".join(f"  <url><loc>{SITE}{lang_path(c)}</loc><changefreq>hourly</changefreq><priority>1.0</priority></url>{chr(10)}" for c in LANGUAGES)}{"".join(f"  <url><loc>{SITE}{about_path(c)}</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>{chr(10)}" for c in LANGUAGES)}</urlset>
'''.encode(), "application/xml"),
    "/site.webmanifest": (json.dumps({
        "name": "World News", "short_name": "World News", "start_url": "/", "display": "standalone",
        "background_color": "#faf8f3", "theme_color": "#faf8f3",
        "icons": [{"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                  {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    }).encode(), "application/manifest+json"),
}
NOT_FOUND = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found · World News</title>
<body style="font:18px/1.5 Georgia,serif;max-width:560px;margin:15vh auto;padding:0 24px;background:#faf8f3;color:#111">
<h1 style="font-size:40px;margin:0 0 8px">Page not found</h1>
<p>This page doesn't exist. <a href="/" style="color:#111">Go to the latest headlines</a></p></body></html>""".encode()


# --- The About page: what the site is, how it works, and every newsroom ---
HOMEPAGES = {  # feed addresses that aren't the website
    "BBC World": "https://www.bbc.com/news/world", "BBC Mundo": "https://www.bbc.com/mundo",
    "BBC Afrique": "https://www.bbc.com/afrique", "BBC News Brasil": "https://www.bbc.com/portuguese",
    "BBC عربي": "https://www.bbc.com/arabic", "BBC Русская служба": "https://www.bbc.com/russian",
    "BBC 中文": "https://www.bbc.com/zhongwen/simp", "BBC हिंदी": "https://www.bbc.com/hindi",
    "BBC Türkçe": "https://www.bbc.com/turkce", "BBC 日本語": "https://www.bbc.com/japanese",
    "BBC Indonesia": "https://www.bbc.com/indonesia", "NDTV इंडिया": "https://ndtv.in",
    "Público": "https://www.publico.pt", "Die Zeit": "https://www.zeit.de", "लाइव हिन्दुस्तान": "https://www.livehindustan.com",
    "El País": "https://elpais.com", "NHK": "https://www3.nhk.or.jp/news/",
}


def homepage(name, feed_url):
    host = urllib.parse.urlparse(feed_url).netloc
    for prefix in ("feeds.", "rss."):
        if host.startswith(prefix):
            host = "www." + host[len(prefix):]
    return HOMEPAGES.get(name, "https://" + host)


# The About page's words in each language. {n} = this language's newsrooms, {langs} = number of languages, {backups} = newsroom names.
ABOUT_KEYS = ["title", "lede", "how", "how_read", "how_group", "how_link", "how_backup", "privacy", "no_ads", "saved", "loads",
              "rooms", "others", "others_note", "latest", "back"]
ABOUT_T = {
    "en": ["About World News",
        "World News puts the latest headlines from {n} newsrooms on every continent on one page, in {langs} languages, so you can see what the world is reporting without visiting each site.",
        "How it works",
        "Every 10 minutes the site reads each newsroom's public news feed and collects its newest headlines.",
        "When several newsrooms report the same event, it is shown once, with links to the other versions and a button to compare all the headlines.",
        "Every headline links to the original article on the publisher's own site. The headlines, summaries and pictures belong to those publishers.",
        "A few newsrooms block automatic feed readers ({backups}), so their headlines come through Bing News and Google News instead.",
        "Your choices and privacy",
        "There are no accounts and no ads. A privacy-friendly counter (GoatCounter) counts page views without cookies and without following anyone across sites, so we know how many people visit.",
        "Your language, light or dark mode and the newsrooms you hide are saved only in your own browser.",
        "Fonts load from Google Fonts, and pictures load straight from each publisher's site.",
        "The newsrooms", "Newsrooms in other languages",
        "Pick a language at the top of the front page to read news written in it, by newsrooms that publish in that language.",
        "Latest headlines", "Back to the headlines"],
    "es": ["Acerca de World News",
        "World News reúne en una sola página los últimos titulares de {n} redacciones que publican en español, para que veas qué se cuenta en el mundo sin visitar cada sitio. Está disponible en {langs} idiomas.",
        "Cómo funciona",
        "Cada 10 minutos, el sitio lee el canal público de noticias de cada redacción y recoge sus titulares más recientes.",
        "Cuando varias redacciones informan del mismo hecho, aparece una sola vez, con enlaces a las otras versiones y un botón para comparar todos los titulares.",
        "Cada titular enlaza al artículo original en el sitio del medio. Los titulares, resúmenes e imágenes pertenecen a esos medios.",
        "Algunas redacciones bloquean los lectores automáticos ({backups}), así que sus titulares llegan a través de Bing News y Google News.",
        "Tus opciones y tu privacidad",
        "No hay cuentas ni anuncios. Un contador respetuoso con la privacidad (GoatCounter) cuenta las páginas vistas sin cookies y sin seguir a nadie por otros sitios, para saber cuántas personas nos visitan.",
        "Tu idioma, el modo claro u oscuro y los medios que ocultas se guardan solo en tu navegador.",
        "Las tipografías se cargan desde Google Fonts y las imágenes, directamente desde el sitio de cada medio.",
        "Las redacciones", "Redacciones en otros idiomas",
        "Elige un idioma en la parte superior de la portada para leer noticias escritas en él, de redacciones que publican en ese idioma.",
        "Últimos titulares", "Volver a los titulares"],
    "fr": ["À propos de World News",
        "World News réunit sur une seule page les derniers titres de {n} rédactions francophones, pour voir ce que rapporte le monde sans visiter chaque site. Le site existe en {langs} langues.",
        "Comment ça marche",
        "Toutes les 10 minutes, le site lit le flux d'actualités public de chaque rédaction et récupère ses titres les plus récents.",
        "Quand plusieurs rédactions couvrent le même événement, il n'apparaît qu'une fois, avec des liens vers les autres versions et un bouton pour comparer tous les titres.",
        "Chaque titre renvoie à l'article original sur le site du média. Les titres, résumés et images appartiennent à ces médias.",
        "Quelques rédactions bloquent les lecteurs de flux automatiques ({backups}) ; leurs titres passent donc par Bing News et Google News.",
        "Vos choix et votre vie privée",
        "Il n'y a ni compte ni publicité. Un compteur respectueux de la vie privée (GoatCounter) compte les pages vues sans cookies et sans suivre personne d'un site à l'autre, pour savoir combien de personnes nous visitent.",
        "Votre langue, le mode clair ou sombre et les médias que vous masquez sont enregistrés uniquement dans votre navigateur.",
        "Les polices sont chargées depuis Google Fonts et les images directement depuis le site de chaque média.",
        "Les rédactions", "Rédactions dans d'autres langues",
        "Choisissez une langue en haut de la page d'accueil pour lire des articles écrits dans cette langue, par des rédactions qui y publient.",
        "Derniers titres", "Retour aux titres"],
    "de": ["Über World News",
        "World News zeigt die neuesten Schlagzeilen von {n} deutschsprachigen Redaktionen auf einer Seite. So sehen Sie, was die Welt berichtet, ohne jede Website einzeln zu besuchen. Die Seite gibt es in {langs} Sprachen.",
        "So funktioniert es",
        "Alle 10 Minuten liest die Seite den öffentlichen Nachrichten-Feed jeder Redaktion und sammelt die neuesten Schlagzeilen.",
        "Berichten mehrere Redaktionen über dasselbe Ereignis, erscheint es nur einmal, mit Links zu den anderen Versionen und einer Schaltfläche zum Vergleichen aller Schlagzeilen.",
        "Jede Schlagzeile führt zum Originalartikel auf der Website des Mediums. Schlagzeilen, Zusammenfassungen und Bilder gehören den jeweiligen Medien.",
        "Einige Redaktionen blockieren automatische Feed-Leser ({backups}). Ihre Schlagzeilen kommen deshalb über Bing News und Google News.",
        "Ihre Auswahl und Ihre Privatsphäre",
        "Es gibt keine Konten und keine Werbung. Ein datenschutzfreundlicher Zähler (GoatCounter) zählt Seitenaufrufe ohne Cookies und ohne jemanden über andere Websites zu verfolgen, damit wir wissen, wie viele Menschen uns besuchen.",
        "Ihre Sprache, der helle oder dunkle Modus und ausgeblendete Redaktionen werden nur in Ihrem eigenen Browser gespeichert.",
        "Schriften werden von Google Fonts geladen, Bilder direkt von der Website des jeweiligen Mediums.",
        "Die Redaktionen", "Redaktionen in anderen Sprachen",
        "Wählen Sie oben auf der Startseite eine Sprache, um Nachrichten von Redaktionen zu lesen, die in dieser Sprache veröffentlichen.",
        "Neueste Schlagzeilen", "Zurück zu den Schlagzeilen"],
    "pt": ["Sobre o World News",
        "O World News reúne em uma só página as últimas manchetes de {n} redações que publicam em português, para você ver o que o mundo está noticiando sem visitar cada site. Está disponível em {langs} idiomas.",
        "Como funciona",
        "A cada 10 minutos, o site lê o feed público de notícias de cada redação e reúne as manchetes mais recentes.",
        "Quando várias redações noticiam o mesmo fato, ele aparece uma só vez, com links para as outras versões e um botão para comparar todas as manchetes.",
        "Cada manchete leva ao artigo original no site do veículo. As manchetes, os resumos e as imagens pertencem a esses veículos.",
        "Algumas redações bloqueiam leitores automáticos de feeds ({backups}), por isso suas manchetes chegam pelo Bing News e pelo Google News.",
        "Suas escolhas e sua privacidade",
        "Não há contas nem anúncios. Um contador que respeita a privacidade (GoatCounter) conta as visualizações de página sem cookies e sem seguir ninguém por outros sites, para sabermos quantas pessoas nos visitam.",
        "Seu idioma, o modo claro ou escuro e os veículos que você oculta ficam salvos apenas no seu navegador.",
        "As fontes são carregadas do Google Fonts, e as imagens vêm diretamente do site de cada veículo.",
        "As redações", "Redações em outros idiomas",
        "Escolha um idioma no topo da página inicial para ler notícias escritas nele, por redações que publicam nesse idioma.",
        "Últimas manchetes", "Voltar às manchetes"],
    "ar": ["عن World News",
        "يجمع World News في صفحة واحدة أحدث العناوين من {n} غرف أخبار تنشر باللغة العربية، لترى ما يتناوله العالم دون زيارة كل موقع على حدة. الموقع متاح بعدد من اللغات يبلغ {langs}.",
        "كيف يعمل الموقع",
        "كل 10 دقائق يقرأ الموقع خلاصة الأخبار العامة لكل غرفة أخبار ويجمع أحدث عناوينها.",
        "عندما تغطي عدة غرف أخبار الحدث نفسه، يظهر مرة واحدة مع روابط إلى النسخ الأخرى وزر لمقارنة كل العناوين.",
        "يقود كل عنوان إلى المقال الأصلي على موقع الناشر. العناوين والملخصات والصور ملك لهؤلاء الناشرين.",
        "تحجب بعض غرف الأخبار قارئات الخلاصات الآلية ({backups})، لذلك تصل عناوينها عبر Bing News وGoogle News.",
        "خياراتك وخصوصيتك",
        "لا توجد حسابات ولا إعلانات. يحصي عدّاد يحترم الخصوصية (GoatCounter) مشاهدات الصفحات من دون ملفات تعريف الارتباط ومن دون تتبع أي شخص عبر المواقع، لنعرف عدد الزوار.",
        "تُحفظ لغتك والوضع الفاتح أو الداكن وغرف الأخبار التي تخفيها في متصفحك فقط.",
        "تُحمَّل الخطوط من Google Fonts، وتُحمَّل الصور مباشرة من موقع كل ناشر.",
        "غرف الأخبار", "غرف أخبار بلغات أخرى",
        "اختر لغة من أعلى الصفحة الرئيسية لقراءة أخبار مكتوبة بها من غرف أخبار تنشر بتلك اللغة.",
        "أحدث العناوين", "العودة إلى العناوين"],
    "ru": ["О сайте World News",
        "World News собирает на одной странице свежие заголовки из {n} редакций, пишущих на русском языке, чтобы вы видели, о чём сообщают в мире, не заходя на каждый сайт. Количество языков на сайте: {langs}.",
        "Как это работает",
        "Каждые 10 минут сайт читает открытую новостную ленту каждой редакции и собирает самые свежие заголовки.",
        "Если об одном событии пишут несколько редакций, оно показывается один раз, со ссылками на другие версии и кнопкой для сравнения всех заголовков.",
        "Каждый заголовок ведёт к оригинальной статье на сайте издания. Заголовки, краткие описания и изображения принадлежат этим изданиям.",
        "Некоторые редакции блокируют автоматическое чтение лент ({backups}), поэтому их заголовки поступают через Bing News и Google News.",
        "Ваш выбор и конфиденциальность",
        "Здесь нет ни учётных записей, ни рекламы. Счётчик GoatCounter, бережно относящийся к конфиденциальности, считает просмотры страниц без файлов cookie и не отслеживает людей на других сайтах. Так мы узнаём, сколько людей к нам заходит.",
        "Язык, светлая или тёмная тема и скрытые вами издания сохраняются только в вашем браузере.",
        "Шрифты загружаются из Google Fonts, а изображения — напрямую с сайтов изданий.",
        "Редакции", "Редакции на других языках",
        "Выберите язык в верхней части главной страницы, чтобы читать новости редакций, которые на нём пишут.",
        "Свежие заголовки", "Назад к заголовкам"],
    "zh": ["关于 World News",
        "World News 把 {n} 家中文媒体的最新标题汇集在一个页面上，让您不必逐一访问各个网站，就能了解世界正在报道什么。本站提供 {langs} 种语言。",
        "运作方式",
        "本站每 10 分钟读取一次各家媒体的公开新闻源，收集最新标题。",
        "当多家媒体报道同一事件时，只显示一次，并附上其他版本的链接和一个用于比较所有标题的按钮。",
        "每条标题都链接到媒体自己网站上的原文。标题、摘要和图片归这些媒体所有。",
        "少数媒体会屏蔽自动读取（{backups}），因此它们的标题通过 Bing News 和 Google News 获取。",
        "您的选择与隐私",
        "本站没有账户，也没有广告。注重隐私的计数器（GoatCounter）只统计页面浏览量，不使用 Cookie，也不会跨网站跟踪任何人，让我们知道有多少人访问。",
        "您选择的语言、浅色或深色模式以及隐藏的媒体只保存在您自己的浏览器中。",
        "字体从 Google Fonts 加载，图片直接从各媒体的网站加载。",
        "媒体列表", "其他语言的媒体",
        "在首页顶部选择一种语言，即可阅读以该语言发布的媒体所写的新闻。",
        "最新标题", "返回标题页"],
    "hi": ["World News के बारे में",
        "World News हिंदी में प्रकाशित करने वाले {n} न्यूज़रूम की ताज़ा सुर्खियाँ एक ही पेज पर लाता है, ताकि आप हर साइट पर जाए बिना देख सकें कि दुनिया में क्या ख़बर है। यह साइट {langs} भाषाओं में उपलब्ध है।",
        "यह कैसे काम करता है",
        "हर 10 मिनट में साइट हर न्यूज़रूम की सार्वजनिक न्यूज़ फ़ीड पढ़ती है और उसकी सबसे नई सुर्खियाँ जुटाती है।",
        "जब कई न्यूज़रूम एक ही घटना की ख़बर देते हैं, तो वह एक ही बार दिखती है, साथ में दूसरे संस्करणों के लिंक और सभी सुर्खियों की तुलना करने का बटन होता है।",
        "हर सुर्खी प्रकाशक की अपनी साइट पर मूल लेख से जुड़ी है। सुर्खियाँ, सारांश और तस्वीरें उन्हीं प्रकाशकों की हैं।",
        "कुछ न्यूज़रूम स्वचालित फ़ीड रीडर को रोकते हैं ({backups}), इसलिए उनकी सुर्खियाँ Bing News और Google News के ज़रिए आती हैं।",
        "आपकी पसंद और निजता",
        "यहाँ न कोई अकाउंट है, न विज्ञापन। निजता का ध्यान रखने वाला काउंटर (GoatCounter) बिना कुकी के और किसी को दूसरी साइटों पर ट्रैक किए बिना पेज व्यू गिनता है, ताकि हमें पता चले कि कितने लोग आते हैं।",
        "आपकी भाषा, लाइट या डार्क मोड और आपके छिपाए हुए न्यूज़रूम केवल आपके अपने ब्राउज़र में सेव होते हैं।",
        "फ़ॉन्ट Google Fonts से लोड होते हैं और तस्वीरें सीधे हर प्रकाशक की साइट से।",
        "न्यूज़रूम", "दूसरी भाषाओं के न्यूज़रूम",
        "मुख्य पेज पर सबसे ऊपर कोई भाषा चुनें और उसी भाषा में प्रकाशित करने वाले न्यूज़रूम की ख़बरें पढ़ें।",
        "ताज़ा सुर्खियाँ", "सुर्खियों पर वापस जाएँ"],
    "tr": ["World News hakkında",
        "World News, Türkçe yayın yapan {n} haber merkezinin son manşetlerini tek sayfada toplar; böylece her siteyi ayrı ayrı ziyaret etmeden dünyada nelerin haber olduğunu görebilirsiniz. Site {langs} dilde sunulur.",
        "Nasıl çalışır",
        "Site her 10 dakikada bir her haber merkezinin herkese açık haber akışını okur ve en yeni manşetleri toplar.",
        "Aynı olayı birden fazla haber merkezi verdiğinde haber bir kez gösterilir; yanında diğer sürümlerin bağlantıları ve tüm manşetleri karşılaştırma düğmesi bulunur.",
        "Her manşet, yayıncının kendi sitesindeki özgün habere gider. Manşetler, özetler ve görseller bu yayıncılara aittir.",
        "Bazı haber merkezleri otomatik akış okuyucularını engeller ({backups}); bu yüzden onların manşetleri Bing News ve Google News üzerinden gelir.",
        "Tercihleriniz ve gizliliğiniz",
        "Hesap da reklam da yoktur. Gizliliğe saygılı bir sayaç (GoatCounter), kaç kişinin ziyaret ettiğini bilmemiz için sayfa görüntülemelerini çerez kullanmadan ve kimseyi siteler arasında izlemeden sayar.",
        "Diliniz, açık veya koyu mod ve gizlediğiniz kaynaklar yalnızca kendi tarayıcınızda saklanır.",
        "Yazı tipleri Google Fonts'tan, görseller ise doğrudan her yayıncının sitesinden yüklenir.",
        "Haber merkezleri", "Diğer dillerdeki haber merkezleri",
        "Ana sayfanın üst kısmından bir dil seçerek o dilde yayın yapan haber merkezlerinin haberlerini okuyabilirsiniz.",
        "Son manşetler", "Manşetlere dön"],
    "ja": ["World News について",
        "World News は、日本語で発信する {n} の報道機関の最新の見出しを 1 ページにまとめています。各サイトを訪れなくても、世界で何が報じられているかがわかります。{langs} の言語で利用できます。",
        "仕組み",
        "10 分ごとに各報道機関の公開ニュースフィードを読み取り、最新の見出しを集めます。",
        "複数の報道機関が同じ出来事を報じた場合は 1 つにまとめ、ほかの記事へのリンクと、すべての見出しを比較できるボタンを表示します。",
        "見出しはすべて、配信元のサイトにある元の記事につながります。見出し、要約、画像の権利は各配信元にあります。",
        "一部の報道機関は自動でのフィード読み取りを制限しているため（{backups}）、その見出しは Bing News と Google News を通じて取得しています。",
        "設定とプライバシー",
        "アカウントも広告もありません。訪問者数を知るため、プライバシーに配慮したカウンター（GoatCounter）でページの表示回数を数えていますが、Cookie は使わず、サイトをまたいだ追跡もしません。",
        "言語、ライトモードとダークモードの設定、非表示にした報道機関は、お使いのブラウザにのみ保存されます。",
        "フォントは Google Fonts から、画像は各配信元のサイトから直接読み込まれます。",
        "報道機関", "ほかの言語の報道機関",
        "トップページの上部で言語を選ぶと、その言語で発信する報道機関のニュースを読めます。",
        "最新の見出し", "見出しに戻る"],
    "id": ["Tentang World News",
        "World News menampilkan judul berita terbaru dari {n} redaksi berbahasa Indonesia dalam satu halaman, sehingga Anda bisa melihat apa yang diberitakan dunia tanpa mengunjungi setiap situs. Situs ini tersedia dalam {langs} bahasa.",
        "Cara kerjanya",
        "Setiap 10 menit, situs ini membaca umpan berita publik setiap redaksi dan mengumpulkan judul terbarunya.",
        "Jika beberapa redaksi memberitakan peristiwa yang sama, berita itu ditampilkan satu kali, dengan tautan ke versi lain dan tombol untuk membandingkan semua judul.",
        "Setiap judul mengarah ke artikel asli di situs penerbitnya. Judul, ringkasan, dan gambar adalah milik penerbit tersebut.",
        "Beberapa redaksi memblokir pembaca umpan otomatis ({backups}), jadi judul mereka diambil melalui Bing News dan Google News.",
        "Pilihan dan privasi Anda",
        "Tidak ada akun dan tidak ada iklan. Penghitung yang menjaga privasi (GoatCounter) menghitung tampilan halaman tanpa cookie dan tanpa melacak siapa pun di situs lain, agar kami tahu berapa banyak orang yang berkunjung.",
        "Bahasa Anda, mode terang atau gelap, dan redaksi yang Anda sembunyikan hanya disimpan di peramban Anda sendiri.",
        "Fon dimuat dari Google Fonts, dan gambar dimuat langsung dari situs setiap penerbit.",
        "Daftar redaksi", "Redaksi dalam bahasa lain",
        "Pilih bahasa di bagian atas halaman depan untuk membaca berita dari redaksi yang terbit dalam bahasa tersebut.",
        "Judul terbaru", "Kembali ke judul berita"],
    "mk": ["За World News",
        "World News ги собира на една страница најновите наслови од {n} редакции што објавуваат на македонски, за да видите што се случува без да ја посетувате секоја страница одделно. Достапен е на {langs} јазици.",
        "Како работи",
        "На секои 10 минути страницата го чита јавниот канал со вести на секоја редакција и ги собира најновите наслови.",
        "Кога повеќе редакции објавуваат за ист настан, тој се прикажува еднаш, со врски до другите верзии и копче за споредба на сите наслови.",
        "Секој наслов води до оригиналната статија на страницата на медиумот. Насловите, кратките описи и сликите им припаѓаат на тие медиуми.",
        "Неколку редакции блокираат автоматско читање вести ({backups}), па нивните наслови доаѓаат преку Bing News и Google News.",
        "Вашиот избор и приватност",
        "Нема кориснички сметки и нема реклами. Бројач што ја почитува приватноста (GoatCounter) ги брои прегледите на страниците без колачиња и без следење на луѓето по други страници, за да знаеме колку луѓе нè посетуваат.",
        "Вашиот јазик, светлиот или темниот режим и редакциите што ги криете се чуваат само во вашиот прелистувач.",
        "Фонтовите се вчитуваат од Google Fonts, а сликите директно од страницата на секој медиум.",
        "Редакциите", "Редакции на други јазици",
        "Изберете јазик на врвот од почетната страница за да читате вести од редакции што објавуваат на тој јазик.",
        "Најнови наслови", "Назад кон насловите"],
}
assert set(ABOUT_T) == set(LANGUAGES) and all(len(v) == len(ABOUT_KEYS) for v in ABOUT_T.values()), "every language needs every About phrase"
ABOUT_NONCE = secrets.token_urlsafe(16)


def newsroom_list(feeds):
    return "".join(f'<li><a href="{html.escape(homepage(name, url))}" target="_blank" rel="noopener">{html.escape(name)}</a></li>'
                   for name, _, url in feeds)


def about_page(code):
    feeds = LANGUAGES[code][2]
    numbers = {"{n}": str(len(feeds)), "{langs}": str(len(LANGUAGES))}
    a = {}
    for key, text in zip(ABOUT_KEYS, ABOUT_T[code]):
        for spot, value in numbers.items():
            text = text.replace(spot, value)
        # <bdi> keeps the English names together inside right-to-left text.
        a[key] = html.escape(text).replace("{backups}", '<bdi dir="ltr">' + html.escape(", ".join(sorted(BACKUP))) + "</bdi>")
    head = fill(PAGE[:PAGE.index("</head>")], code, about_path(code), nonce=ABOUT_NONCE, page="about")
    head = head.replace(html.escape(T[code]["title"]), a["title"])  # the tab title and the share title
    # This language's newsrooms by region, then the newsrooms of every other language.
    lists = "".join(f"<div><h3>{html.escape(T[code]['regions'][r])}</h3><ul>{newsroom_list([f for f in feeds if f[1] == r])}</ul></div>"
                    for r in REGION_KEYS if any(f[1] == r for f in feeds))
    others = "".join(f'<div lang="{c}" dir="{v[1]}"><h3><a href="{about_path(c)}">{html.escape(v[0])}</a></h3><ul>{newsroom_list(v[2])}</ul></div>'
                     for c, v in LANGUAGES.items() if c != code)
    home = lang_path(code)
    return f"""{head}</head>
<body>
<header class="wrap about-top"><a class="name" href="{home}">World News</a><a href="{home}">{a["latest"]}</a></header>
<main class="wrap"><article class="about">
  <h1>{a["title"]}</h1>
  <p class="lede">{a["lede"]}</p>

  <h2>{a["how"]}</h2>
  <ul><li>{a["how_read"]}</li><li>{a["how_group"]}</li><li>{a["how_link"]}</li><li>{a["how_backup"]}</li></ul>

  <h2>{a["privacy"]}</h2>
  <ul><li>{a["no_ads"]}</li><li>{a["saved"]}</li><li>{a["loads"]}</li></ul>

  <h2>{a["rooms"]}</h2>
  <div class="regions">{lists}</div>

  <h2>{a["others"]}</h2>
  <p>{a["others_note"]}</p>
  <div class="others">{others}</div>
</article></main>
<footer><div class="wrap foot">{html.escape(T[code]["footer"])}<a href="{home}">{a["back"]}</a></div></footer>
</body></html>""".encode()


# /about is English, /es/about is Spanish, and so on (with or without a slash at the end).
ABOUT = {}
for _code in LANGUAGES:
    ABOUT[about_path(_code)] = ABOUT[about_path(_code) + "/"] = about_page(_code)


# --- Story pages: /story/<id> (or /es/story/<id>...) shows how every newsroom reported one story ---
STORY_NONCE = secrets.token_urlsafe(16)
STORY_PATH = re.compile(r"/(?:([a-z]{2})/)?story/([0-9a-f]{10})/?")
story_heads = {}  # language -> the top part of its story pages, renewed with the news
STORY_SCRIPT = """
const root = document.documentElement, W = __WORDS__;
const dark = root.dataset.theme ? root.dataset.theme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
root.classList.toggle("is-dark", dark);
// Dates in the reader's own time zone and the page's language.
const known = Intl.DateTimeFormat.supportedLocalesOf([root.lang]).length > 0;
document.querySelectorAll("time").forEach(t => {
  const d = new Date(t.dateTime), two = n => String(n).padStart(2, "0");
  t.textContent = known || !W.months
    ? d.toLocaleString(root.lang, { day:"numeric", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit" })
    : d.getDate() + " " + W.months.split("|")[d.getMonth()] + " " + d.getFullYear() + ", " + two(d.getHours()) + ":" + two(d.getMinutes());
});
document.getElementById("copy").addEventListener("click", async e => {
  const url = document.querySelector("link[rel=canonical]").href;
  try { await navigator.clipboard.writeText(url); e.target.textContent = W.link_copied; }
  catch (err) { prompt(W.copy_prompt, url); }
});
// A picture that no longer loads, or is too small to look sharp, is taken away.
const img = document.querySelector("figure img");
if (img) {
  const check = () => { if (img.naturalWidth < 300) img.closest("figure").remove(); };
  if (img.complete) check(); else { img.addEventListener("load", check); img.addEventListener("error", check); }
}
"""


def story_path(story):
    return f'{lang_path(story["lang"])}story/{story["id"]}'


def story_head(code):
    """The top of a story page in one language. The __S_...__ spots are filled in for each story."""
    head = PAGE[:PAGE.index("</head>")]
    for old, new in [("__ALTERNATES__\n", "__S_robots__"), ("__T_title__", "__S_title__"), ("__T_description__", "__S_about__"),
                     ("__T_tagline__", "__S_about__"), ("__CANON__", "__S_url__"), ('content="website"', 'content="article"'),
                     ("__SITE__/og.png", "__S_image__"),
                     ('<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n', "")]:
        assert old in head, old
        head = head.replace(old, new)
    return fill(head, code, "", nonce=STORY_NONCE)


def story_title(story):
    main = [v for v in story["versions"] if v["link"] == story["main"]]
    return (main or story["versions"])[0]


def story_page(story):
    code, versions, e = story["lang"], story["versions"], html.escape
    t, main = T[code], story_title(story)
    picture = story["image"] if story["image"].startswith("https://") else ""
    names = ", ".join(v["source"] for v in versions)
    spots = {
        "title": main["title"],
        "about": short(f'{t["cmp_title"]}: {names}', 200),
        "url": SITE + story_path(story),
        "image": picture or SITE + "/og.png",
    }
    head = re.sub(r"__S_([a-z]+)__", lambda m: '<meta name="robots" content="noindex">\n' * (len(versions) < 3)
                  if m.group(1) == "robots" else e(spots[m.group(1)]), story_heads[code])
    regions = len({v["region"] for v in versions})
    meta = t["cmp_meta_one" if regions == 1 else "cmp_meta"].replace("{n}", str(len(versions))).replace("{r}", str(regions))

    def when(v):
        if not v["time"]:
            return ""
        moment = time.gmtime(v["time"])
        return f' · <time datetime="{time.strftime("%Y-%m-%dT%H:%M:%SZ", moment)}">{time.strftime("%Y-%m-%d %H:%M", moment)} UTC</time>'

    rows = "".join(
        f'<li class="cmp-row"><div class="kicker"><b>{e(v["source"])}</b> · {e(t["regions"][v["region"]])}{when(v)}'
        + (f'<span class="first">{e(t["first"])}</span>' if i == 0 and v["time"] else "")
        + f'</div><a href="{e(v["link"])}" target="_blank" rel="noopener"><h2>{e(v["title"])}</h2></a>'
        + (f'<p>{e(v["summary"])}</p>' if v["summary"] else "") + "</li>"
        for i, v in enumerate(versions))
    figure = (f'<figure><div class="pic"><img src="{e(picture)}" alt="" width="760" height="428" referrerpolicy="no-referrer"></div>'
              f'<figcaption>{e(main["source"])}</figcaption></figure>') if picture else ""
    # Other big stories of the last 24 hours, so there's somewhere to go next.
    since = time.time() - 86400
    others = sorted((s for s in list(ARCHIVE.values()) if s["lang"] == code and s["id"] != story["id"] and s["start"] > since),
                    key=lambda s: (-len(s["versions"]), -s["start"]))[:5]
    more = "".join(f'<li><a href="{story_path(s)}"><h3>{e(story_title(s)["title"])}</h3></a><div class="kicker">'
                   f'{e(t["compare"].replace("{n}", str(len(s["versions"]))))}</div></li>' for s in others)
    more = f'<section class="more-stories"><h2>{e(t["top"])}</h2><ol>{more}</ol></section>' if others else ""
    home = lang_path(code)
    latest, back = (e(ABOUT_T[code][ABOUT_KEYS.index(k)]) for k in ("latest", "back"))
    script_words = json.dumps({k: t.get(k, "") for k in ("link_copied", "copy_prompt", "months")}, ensure_ascii=False)
    return f"""{head}</head>
<body>
<header class="wrap about-top"><a class="name" href="{home}">World News</a><a href="{home}">{latest}</a></header>
<main class="wrap"><article class="story-page">
  <p class="what">{e(t["cmp_title"])}</p>
  <h1>{e(main["title"])}</h1>
  <div class="story-bar"><div class="cmp-meta">{e(meta)}</div><button class="src-btn" id="copy" type="button">{e(t["copy_link"])}</button></div>
  {figure}
  <ol class="cmp-list">{rows}</ol>
  {more}
  <a class="src-btn" href="{home}">{back}</a>
</article></main>
<footer><div class="wrap foot">{e(t["footer"])}<a href="{about_path(code)}">{e(t["about"])}</a></div></footer>
<script nonce="{STORY_NONCE}">{STORY_SCRIPT.replace("__WORDS__", script_words.replace("<", chr(92) + "u003c"))}</script>
</body></html>""".encode()


def find_story(path):
    """The archived story for an address, or None."""
    m = STORY_PATH.fullmatch(path)
    # Usually the id itself; otherwise the id of another headline that now belongs to a story.
    story = (ARCHIVE.get(m.group(2)) or ARCHIVE.get(STORY_OF.get(m.group(2)))) if m else None
    return story if story and story["lang"] == (m.group(1) or "en") else None


def sitemap():
    """The fixed pages, plus the stories that at least 3 newsrooms reported."""
    big = sorted((s for s in list(ARCHIVE.values()) if len(s["versions"]) >= 3), key=lambda s: -s["start"])[:5000]
    lines = "".join(f'  <url><loc>{SITE}{story_path(s)}</loc><lastmod>{time.strftime("%Y-%m-%d", time.gmtime(s["changed"]))}</lastmod></url>\n' for s in big)
    return FILES["/sitemap.xml"][0].replace(b"</urlset>", lines.encode() + b"</urlset>")


def health():
    """For uptime monitors: 200 when the news is fresh and most feeds work, 503 when something is wrong."""
    get_news()
    failed = sorted(name for name, state in feed_status.items() if state.startswith("error"))
    age = (time.time() - cache["time"]) / 60
    problems = []
    if age > 30:
        problems.append(f"news is {age:.0f} minutes old")
    if len(failed) > len(ALL_FEEDS) // 4:
        problems.append(f"{len(failed)} of {len(ALL_FEEDS)} feeds are failing")
    report = {
        "status": "problem" if problems else "ok",
        "problems": problems,
        "stories": {code: len(c["articles"]) for code, c in cache["langs"].items()},
        "feeds_ok": len(ALL_FEEDS) - len(failed),
        "feeds_failing": failed,
        "news_age_minutes": round(age, 1),
        "story_pages": len(ARCHIVE),
        "saved_stories_read": archive_read["done"],
    }
    return (503 if problems else 200), json.dumps(report, indent=1).encode()


# Each language has its own address: / is English, /es/ is Spanish, and so on.
PAGE_PATHS = {"/index.html": "en"}
for _code in LANGUAGES:
    PAGE_PATHS[lang_path(_code)] = _code
    PAGE_PATHS[lang_path(_code).rstrip("/") or "/"] = _code


# --- Security: what browsers may do with our pages ---
SAFE_HEADERS = {
    "X-Content-Type-Options": "nosniff",                           # files are only treated as what they say they are
    "X-Frame-Options": "DENY",                                      # other sites can't show us inside a frame (clickjacking)
    "Referrer-Policy": "strict-origin-when-cross-origin",           # publishers see the site, not the exact page
    "Strict-Transport-Security": "max-age=31536000",                # browsers always use https
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def page_policy(nonce):
    """Content Security Policy: only our own scripts (with the page's nonce) may run; pictures may come from any https site."""
    counter = f" https://{GOATCOUNTER}.goatcounter.com" if GOATCOUNTER else ""
    return ("default-src 'none'; "
            f"script-src 'nonce-{nonce}'" + (" https://gc.zgo.at" if GOATCOUNTER else "") + "; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; img-src 'self' https: data:; "
            f"connect-src 'self'{counter}; manifest-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'")


class Handler(BaseHTTPRequestHandler):
    server_version = "WorldNews"  # don't announce the Python version
    sys_version = ""
    timeout = 20  # seconds: connections that stall are closed, so they can't tie up the server

    def do_HEAD(self):
        # Hosting sites and uptime monitors send HEAD requests to check the site is alive.
        if self.path.split("?")[0] == "/health":
            self.send_response(health()[0])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        path, _, query = self.path.partition("?")
        path = path.split("#")[0]
        status, cache_for = 200, 60
        policy = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"  # for everything that isn't a page
        if path == "/sitemap.xml":
            get_news()
            body, content_type, cache_for = sitemap(), "application/xml", 3600
        elif path in FILES:
            body, content_type = FILES[path]
            cache_for = 86400  # icons and pictures rarely change: browsers may keep them for a day
        elif path == "/api/news":
            code = urllib.parse.parse_qs(query).get("lang", ["en"])[0]
            get_news()
            body = cache["langs"][code if code in LANGUAGES else "en"]["json"]
            content_type = "application/json"
        elif path == "/health":
            status, body = health()
            content_type, cache_for = "application/json", 0
        elif path == "/api/status":  # which feeds loaded, and why the others failed
            get_news()
            body = json.dumps(dict(sorted(feed_status.items())), indent=1).encode()
            content_type = "application/json"
        elif path == "/api/archive":  # the newest story pages, for the GitHub job that saves them
            body, content_type = archive_json(3), "application/json"
        elif STORY_PATH.fullmatch(path):
            get_news()
            story = find_story(path)
            content_type = "text/html; charset=utf-8"
            if story:
                body, policy = story_page(story), page_policy(STORY_NONCE)
            else:  # if the saved stories couldn't be read yet, it may still turn up: 503 means "try again later"
                status, body, cache_for = (404 if archive_read["done"] else 503), NOT_FOUND, 0
        elif path in ABOUT:
            body, content_type, cache_for = ABOUT[path], "text/html; charset=utf-8", 3600
            policy = page_policy(ABOUT_NONCE)
        elif path in PAGE_PATHS:
            get_news()
            page = cache["langs"][PAGE_PATHS[path]]
            body, policy = page["page"], page_policy(page["nonce"])
            content_type = "text/html; charset=utf-8"
        else:
            status, body, content_type, cache_for = 404, NOT_FOUND, "text/html; charset=utf-8", 0
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", f"public, max-age={cache_for}" if cache_for else "no-store")
        self.send_header("Content-Security-Policy", policy)
        for name, value in SAFE_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__" and sys.argv[1:2] == ["save"]:
    save_archive(sys.argv[2])  # python world_news.py save stories.json (the GitHub job runs this)
elif __name__ == "__main__":
    # Online hosts (like Render) tell us which port to use with PORT.
    # On your own PC it falls back to 8000.
    port = int(os.environ.get("PORT", 8000))
    # Some consoles (like Windows) can't show every alphabet; show a stand-in instead of crashing.
    sys.stdout.reconfigure(errors="replace")
    threading.Thread(target=refresh_news, daemon=True).start()  # have news ready before the first visitor
    print(f"World News is running! Open http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
