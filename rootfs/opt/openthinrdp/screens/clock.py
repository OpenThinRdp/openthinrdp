# The date of the sign-in screen, in the language of the kiosk.
import time

# day and month in the language of the kiosk (LANGUAGE), not of the system: a system installed in English with
# LANGUAGE=it would show "Monday 12 October"
DAYS = {'en': ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'),
        'de': ('Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'),
        'es': ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'),
        'fr': ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'),
        'it': ('lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica'),
        'nl': ('maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag'),
        'zh': ('星期一', '星期二', '星期三', '星期四', '星期五', '星期六', '星期日')}
MONTHS = {'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
                 'October', 'November', 'December'),
          'de': ('Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September',
                 'Oktober', 'November', 'Dezember'),
          'es': ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre',
                 'octubre', 'noviembre', 'diciembre'),
          'fr': ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
                 'octobre', 'novembre', 'décembre'),
          'it': ('gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre',
                 'ottobre', 'novembre', 'dicembre'),
          'nl': ('januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september',
                 'oktober', 'november', 'december'),
          'zh': ('1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月')}

def today(lang):
    t = time.localtime()
    lang = lang if lang in DAYS else 'en'      # English for English and for every language without names here
    d = DAYS[lang][t.tm_wday]; m = MONTHS[lang][t.tm_mon - 1]
    # Chinese writes the date as 星期一 16 11月: no capital to add, the month follows the day
    # German: Freitag, 4. Dezember
    if lang == 'de': return f"{d}, {t.tm_mday}. {m}"
    # Spanish: Sábado, 6 de diciembre
    if lang == 'es': return f"{d.capitalize()}, {t.tm_mday} de {m}"
    return f"{d} {t.tm_mday} {m}" if lang == 'zh' else f"{d.capitalize()} {t.tm_mday} {m}"
