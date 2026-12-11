#!/usr/bin/env python3
"""Orloj desktop widget: the Prague astronomical clock and a planispheric astrolabe,
driven by the real sky (Sun, Moon, sidereal time), as a borderless desktop widget.

Run:            orloj-widget.py
Render a PNG:   orloj-widget.py --png out.png [--mode both] [--size 400] [--time 2026-12-24T18:00+01:00]

Left button drags it, right button opens the menu. Settings: ~/.config/orloj-widget/config.json
"""
import argparse
import datetime as dt
import io
import json
import math
import os
import sys

import cairo

__version__ = '1.2.0'

# ---------------------------------------------------------------- language
IT = os.environ.get('LANGUAGE', os.environ.get('LANG', '')).lower().startswith('it')
TXT = {
    'clock': ('Orologio di Praga', 'Prague clock'),
    'astro': ('Astrolabio', 'Astrolabe'),
    'both': ('Orologio + astrolabio', 'Clock + astrolabe'),
    'gleason': ('Mappa di Gleason', 'Gleason map'),
    'all': ('Tutti e tre', 'All three'),
    'stack': ('Disposizione', 'Layout'),
    'h': ('Affiancati', 'Side by side'), 'v': ('In colonna', 'Stacked'),
    'size': ('Dimensione', 'Size'),
    'city': ('Luogo (astrolabio e mappa)', 'Place (astrolabe and map)'),
    'here': ('Posizione attuale', 'Current location'),
    'roman': ('Numeri romani', 'Roman numerals'),
    'cet': ('Ora dell\'Europa centrale (come l\'originale)', 'Central European Time (as the original)'),
    'local': ('Ora locale di questo PC', 'This computer\'s local time'),
    'below': ('Sempre sotto le finestre', 'Keep below windows'),
    'autostart': ('Avvia all\'accesso', 'Start at login'),
    'about': ('Informazioni', 'About'),
    'quit': ('Chiudi', 'Quit'),
    'small': ('Piccolo', 'Small'), 'medium': ('Medio', 'Medium'), 'large': ('Grande', 'Large'), 'huge': ('Molto grande', 'Huge'),
    'custom': ('Posizione da config.json', 'Location from config.json'),
}
T = lambda k: TXT[k][0 if IT else 1]
SIGNS_IT = ['Ariete', 'Toro', 'Gemelli', 'Cancro', 'Leone', 'Vergine', 'Bilancia', 'Scorpione', 'Sagittario', 'Capricorno', 'Acquario', 'Pesci']
SIGNS_EN = ['Aries', 'Taurus', 'Gemini', 'Cancer', 'Leo', 'Virgo', 'Libra', 'Scorpio', 'Sagittarius', 'Capricorn', 'Aquarius', 'Pisces']
SIGN_NAMES = SIGNS_IT if IT else SIGNS_EN

# ---------------------------------------------------------------- astronomy (low precision, ~0.01° Sun, ~0.3° Moon)
R = math.pi / 180
EPS = 23.44
sin, cos, tan, atan2 = math.sin, math.cos, math.tan, math.atan2
mod = lambda a, b: a % b
s180 = lambda a: (a + 180) % 360 - 180


def days(t):                       # days since J2000.0 (2000-01-01 12:00 UTC)
    return (t - 946728000.0) / 86400.0


def sun_lon(n):
    L, g = 280.460 + 0.9856474 * n, (357.528 + 0.9856003 * n) * R
    return (L + 1.915 * sin(g) + 0.020 * sin(2 * g)) % 360


def moon_ecl(n):
    L = 218.316 + 13.176396 * n
    M, F = (134.963 + 13.064993 * n) * R, (93.272 + 13.229350 * n) * R
    D, Ms = (297.850 + 12.190749 * n) * R, (357.529 + 0.98560028 * n) * R
    lam = L + 6.289 * sin(M) + 1.274 * sin(2 * D - M) + 0.658 * sin(2 * D) + 0.214 * sin(2 * M) - 0.186 * sin(Ms) - 0.114 * sin(2 * F)
    return lam % 360, 5.128 * sin(F)


def ecl_to_eq(lam, bet=0.0):
    l, b, e = lam * R, bet * R, EPS * R
    ra = atan2(sin(l) * cos(e) - tan(b) * sin(e), cos(l))
    dec = math.asin(sin(b) * cos(e) + cos(b) * sin(e) * sin(l))
    return (ra / R) % 360, dec / R


def gmst(n):
    return (280.46061837 + 360.98564736629 * n) % 360


def hor_to_eq(A, h, phi):
    """altitude/azimuth (A from north through east) -> declination, hour angle (west positive), degrees"""
    A, h, f = A * R, h * R, phi * R
    sd = sin(f) * sin(h) + cos(f) * cos(h) * cos(A)
    H = atan2(-sin(A) * cos(h), sin(h) * cos(f) - cos(h) * cos(A) * sin(f))
    return math.asin(max(-1, min(1, sd))) / R, H / R


def eq_to_hor(dec, H, phi):
    d, H, f = dec * R, H * R, phi * R
    sh = sin(f) * sin(d) + cos(f) * cos(d) * cos(H)
    A = atan2(-cos(d) * sin(H), sin(d) * cos(f) - cos(d) * cos(H) * sin(f))
    return (A / R) % 360, math.asin(max(-1, min(1, sh))) / R


def semi_arc(dec, phi, h0=0.0):
    """hour angle (deg) at which a body of declination dec crosses altitude h0; 0/180 when it never does"""
    c = (sin(h0 * R) - sin(phi * R) * sin(dec * R)) / (cos(phi * R) * cos(dec * R))
    return math.acos(max(-1.0, min(1.0, c))) / R


class Sky:
    def __init__(self, t, lat, lon):
        n = days(t)
        self.t, self.lat, self.lon = t, lat, lon
        self.lst = (gmst(n) + lon) % 360
        self.lam = sun_lon(n)
        self.sra, self.sdec = ecl_to_eq(self.lam)
        self.mlam, self.mbet = moon_ecl(n)
        self.mra, self.mdec = ecl_to_eq(self.mlam, self.mbet)
        self.elong = (self.mlam - self.lam) % 360
        self.H_sun = s180(self.lst - self.sra)
        self.H_moon = s180(self.lst - self.mra)
        L0 = (280.460 + 0.9856474 * n) % 360
        self.eot = s180(L0 - 0.0057183 - self.sra) * 4      # minutes, apparent - mean

    def sun_times(self):
        """true sunrise / transit / sunset of today as unix times"""
        H0 = semi_arc(self.sdec, self.lat, -0.833)
        day0 = math.floor(self.t / 86400) * 86400
        noon = day0 + (12 - self.lon / 15 - self.eot / 60) * 3600
        if noon - self.t > 43200: noon -= 86400
        if self.t - noon > 43200: noon += 86400
        return noon - H0 * 240, noon, noon + H0 * 240

    def illum(self):
        return (1 - cos(self.elong * R)) / 2


def hm(t, tz=None):
    return dt.datetime.fromtimestamp(t, tz).strftime('%H:%M')


# ---------------------------------------------------------------- dial geometry
class Dial:
    """Stereographic projection from the south celestial pole: north pole at the centre,
    tropic of Capricorn at radius rc, meridian (H = 0) at the top, sky turning clockwise."""

    def __init__(self, cx, cy, rc):
        self.cx, self.cy, self.rc = cx, cy, rc
        self.req = rc / tan((90 + EPS) / 2 * R)

    def r(self, dec):
        return self.req * tan((90 - max(dec, -85)) / 2 * R)

    def xy(self, dec, H):
        r = self.r(dec)
        return self.cx + r * sin(H * R), self.cy - r * cos(H * R)

    def at(self, r, th):
        return self.cx + r * sin(th * R), self.cy - r * cos(th * R)


# ---------------------------------------------------------------- cairo helpers
def text(cr, s, x, y, size, col, bold=True, family='DejaVu Serif', angle=0.0, align='c'):
    if size < 4: return
    cr.save()
    cr.select_font_face(family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    xb, yb, w, h, _, _ = cr.text_extents(s)
    cr.translate(x, y)
    if angle: cr.rotate(angle * R)
    cr.move_to({'c': -w / 2, 'l': 0, 'r': -w}[align] - xb, -yb - h / 2)
    cr.set_source_rgba(*col)
    cr.show_text(s)
    cr.new_path()
    cr.restore()


def rgb(h, a=1.0):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def circle(cr, x, y, r):
    cr.new_sub_path(); cr.arc(x, y, r, 0, 2 * math.pi)


def poly(cr, pts, close=False):
    cr.new_sub_path()
    for i, (x, y) in enumerate(pts):
        (cr.line_to if i else cr.move_to)(x, y)
    if close: cr.close_path()


def stroke(cr, col, w, dash=None):
    cr.set_source_rgba(*col); cr.set_line_width(w); cr.set_dash(dash or [])
    cr.stroke(); cr.set_dash([])


def fill(cr, col):
    cr.set_source_rgba(*col); cr.fill()


def moon_ball(cr, x, y, r, elong, sun_dir):
    """half lit disc; sun_dir: screen angle (rad, clockwise from top) towards the Sun"""
    i = math.pi - elong * R
    cr.save(); cr.translate(x, y); cr.rotate(sun_dir - math.pi / 2)
    circle(cr, 0, 0, r); fill(cr, rgb('#e6e8ee'))
    cr.new_path()
    for t in range(-90, 91, 6):
        yy = r * sin(t * R); cr.line_to(-math.sqrt(max(0, r * r - yy * yy)), yy)
    for t in range(90, -91, -6):
        yy = r * sin(t * R); cr.line_to(-cos(i) * math.sqrt(max(0, r * r - yy * yy)), yy)
    cr.close_path(); fill(cr, rgb('#17181d'))
    circle(cr, 0, 0, r); stroke(cr, rgb('#6c6f78'), max(0.6, r * 0.12))
    cr.restore()


def screen_ang(a, b):
    return atan2(b[0] - a[0], -(b[1] - a[1]))


def sun_disc(cr, x, y, r):
    cr.save(); cr.translate(x, y)
    for k in range(12):
        cr.rotate(math.pi / 6)
        cr.move_to(-r * 0.32, -r * 0.9); cr.line_to(0, -r * 1.55); cr.line_to(r * 0.32, -r * 0.9); cr.close_path()
    fill(cr, rgb('#e8c547'))
    circle(cr, 0, 0, r); fill(cr, rgb('#f5c518'))
    circle(cr, 0, 0, r); stroke(cr, rgb('#7a5a00'), max(0.6, r * 0.12))
    cr.restore()


def ecliptic_circle(D, rot):
    """the ecliptic is a circle on the dial: centre and radius from the solstice points"""
    a = D.xy(EPS, rot(90.0)); b = D.xy(-EPS, rot(270.0))
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, math.hypot(a[0] - b[0], a[1] - b[1]) / 2


def ecl_xy(D, rot, lam, bet=0.0):
    ra, dec = ecl_to_eq(lam, bet)
    return D.xy(dec, rot(ra))


def zodiac_ring(cr, D, rot, width, ring_col, line_col, glyph_col, u):
    ex, ey, er = ecliptic_circle(D, rot)
    cr.set_line_width(width); cr.new_path(); cr.arc(ex, ey, er - width / 2, 0, 2 * math.pi)
    cr.set_source_rgba(*ring_col); cr.stroke()
    circle(cr, ex, ey, er); circle(cr, ex, ey, er - width); stroke(cr, line_col, 1.0 * u)
    for k in range(12):
        p = ecl_xy(D, rot, 30 * k); a = atan2(p[1] - ey, p[0] - ex)
        cr.move_to(ex + er * cos(a), ey + er * sin(a)); cr.line_to(ex + (er - width) * cos(a), ey + (er - width) * sin(a))
        stroke(cr, line_col, 1.0 * u)
        m = ecl_xy(D, rot, 30 * k + 15); am = atan2(m[1] - ey, m[0] - ex)
        text(cr, chr(0x2648 + k) + '︎', ex + (er - width / 2) * cos(am), ey + (er - width / 2) * sin(am),
             width * 0.62, glyph_col, bold=False, family='DejaVu Sans', angle=am / R + 90)
    return ex, ey, er


def on_ring(ring, p, width):
    """moves a point radially onto the middle of the zodiac band"""
    ex, ey, er = ring
    a = atan2(p[1] - ey, p[0] - ex)
    return ex + (er - width / 2) * cos(a), ey + (er - width / 2) * sin(a)


ROMAN = ['XII', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI']
PRAGUE = (50.0875, 14.4213)

# ---------------------------------------------------------------- Prague clock face
def clock_hand_angle(t, roman):
    if roman == 'local':
        d = dt.datetime.fromtimestamp(t)
        h = d.hour + d.minute / 60 + d.second / 3600
    else:
        h = ((t / 3600.0) + 1) % 24          # CET, no daylight saving, like the clockwork in Prague
    return (h - 12) * 15


def draw_clock(cr, S, t, cfg):
    lat, lon = PRAGUE
    sk = Sky(t, lat, lon)
    u = S / 400
    D = Dial(S / 2, S / 2, S * 0.335)
    rc, r2, r3 = D.rc, S * 0.415, S * 0.492
    th_hand = clock_hand_angle(t, cfg.get('roman', 'cet'))
    delta = th_hand - sk.H_sun                      # the mechanism runs on clock time, the sky follows it
    rot = lambda ra: sk.lst - ra + delta
    gold, dark = rgb('#e8c547'), rgb('#201a10')

    # outer Bohemian ring: 24 at sunset
    circle(cr, D.cx, D.cy, r3); fill(cr, rgb('#1c1710'))
    circle(cr, D.cx, D.cy, r3 - 1.2 * u); stroke(cr, rgb('#b8913c'), 2.2 * u)
    H0 = semi_arc(sk.sdec, lat)
    for k in range(1, 25):
        th = H0 + k * 15
        x, y = D.at((r2 + r3) / 2, th)
        text(cr, str(k), x, y, 15 * u, gold, angle=th)
        cr.move_to(*D.at(r2 + 2 * u, th + 7.5)); cr.line_to(*D.at(r2 + 7 * u, th + 7.5)); stroke(cr, gold, 1.2 * u)
    # Roman ring (fixed)
    circle(cr, D.cx, D.cy, r2); fill(cr, rgb('#2c3c66'))
    circle(cr, D.cx, D.cy, r2); stroke(cr, gold, 1.6 * u)
    for h in range(24):
        th = h * 15
        x, y = D.at((rc + r2) / 2 + 1 * u, th)
        text(cr, ROMAN[h % 12], x, y, 12.5 * u, gold, angle=th)

    # the dial: night, twilight, day
    cr.save(); circle(cr, D.cx, D.cy, rc); cr.clip()
    circle(cr, D.cx, D.cy, rc); fill(cr, rgb('#0d0d0f'))
    poly(cr, [D.xy(*hor_to_eq(A, -18, lat)) for A in range(0, 361, 3)], True); fill(cr, rgb('#8d3a22'))
    poly(cr, [D.xy(*hor_to_eq(A, 0, lat)) for A in range(0, 361, 3)], True); fill(cr, rgb('#3f6fb0'))
    # unequal (temporal) hours
    for k in range(1, 12):
        pts = []
        for i in range(0, 49):
            dec = -EPS + i * EPS / 24
            a = semi_arc(dec, lat); pts.append(D.xy(dec, -a + k * a / 6))
        poly(cr, pts); stroke(cr, rgb('#111111', 0.9), 1.1 * u)
    for k in range(1, 13):
        dec = -10.0; a = semi_arc(dec, lat)
        text(cr, str(k), *D.xy(dec, -a + (k - 0.5) * a / 6), 11 * u, rgb('#0b0b0b'), angle=-a + (k - 0.5) * a / 6)
    # tropics, equator, horizon
    for dec in (EPS, 0.0):
        circle(cr, D.cx, D.cy, D.r(dec)); stroke(cr, gold, 1.5 * u)
    poly(cr, [D.xy(*hor_to_eq(A, 0, lat)) for A in range(0, 361, 3)], True); stroke(cr, gold, 1.3 * u)
    for s, A, h in (('ORTVS', 95, 3), ('OCCASVS', 265, 3), ('AVRORA', 62, -10), ('CREPVSCVLVM', 298, -10)):
        dec, H = hor_to_eq(A, h, lat)
        x, y = D.xy(dec, H)
        text(cr, s, x, y, 8.5 * u, gold, angle=screen_ang((D.cx, D.cy), (x, y)) / R + 180)
    cr.restore()
    circle(cr, D.cx, D.cy, rc); stroke(cr, gold, 2 * u)

    # zodiac ring
    w = 0.13 * ecliptic_circle(D, rot)[2]
    ring = zodiac_ring(cr, D, rot, w, rgb('#16233f', 0.96), gold, gold, u)
    # star pointer (sidereal time)
    st = rot(0.0)
    cr.move_to(D.cx, D.cy); cr.line_to(*D.at(r2 - 3 * u, st)); stroke(cr, gold, 1.0 * u)
    text(cr, '✶', *D.at(r2 - 3 * u, st), 11 * u, gold, bold=False, family='DejaVu Sans')

    # moon hand and ball
    mp = on_ring(ring, ecl_xy(D, rot, sk.mlam), w)
    ma = screen_ang((D.cx, D.cy), mp) / R
    cr.move_to(D.cx, D.cy); cr.line_to(*D.at(rc * 1.03, ma)); stroke(cr, rgb('#b9bdc6'), 2.2 * u)
    sp = on_ring(ring, ecl_xy(D, rot, sk.lam), w)
    moon_ball(cr, mp[0], mp[1], 7.5 * u, sk.elong, screen_ang(mp, sp))
    # sun hand with its pointing hand, and the Sun on the ecliptic
    cr.move_to(D.cx, D.cy); cr.line_to(*D.at(r2 + 1 * u, th_hand)); stroke(cr, gold, 3.2 * u)
    tip, l, rr = D.at(r2 + 9 * u, th_hand), D.at(r2 - 2 * u, th_hand - 2.2), D.at(r2 - 2 * u, th_hand + 2.2)
    poly(cr, [tip, l, rr], True); fill(cr, gold)
    sun_disc(cr, sp[0], sp[1], 7 * u)
    circle(cr, D.cx, D.cy, 5 * u); fill(cr, rgb('#b8913c'))
    circle(cr, D.cx, D.cy, 5 * u); stroke(cr, dark, 1 * u)
    return sk, th_hand, H0


def clock_info(t, cfg):
    sk, th, H0 = draw_info_cache(t, cfg)
    rise, noon, sset = sk.sun_times()
    bohem = ((th - H0) % 360) / 15
    sign = SIGN_NAMES[int(sk.lam // 30)]
    msign = SIGN_NAMES[int(sk.mlam // 30)]
    ill = round(sk.illum() * 100)
    wax = sk.elong < 180
    a = semi_arc(sk.sdec, PRAGUE[0])
    H = s180(th)
    tz_cet = dt.timezone(dt.timedelta(hours=1))
    roman_lbl = 'CET' if cfg.get('roman', 'cet') == 'cet' else ('ora locale' if IT else 'local time')
    if IT:
        lines = [f"Orologio astronomico di Praga",
                 f"Numeri romani ({roman_lbl}): {hm(t, tz_cet if roman_lbl == 'CET' else None)}",
                 f"Ora boema: {bohem:.1f} ore dal tramonto",
                 (f"Ora ineguale: {int((H + a) / (2 * a) * 12) + 1}ª del giorno" if abs(H) < a else "Notte"),
                 f"Sole in {sign} · Luna in {msign}",
                 f"Luna {'crescente' if wax else 'calante'}, illuminata al {ill}%",
                 f"A Praga oggi: alba {hm(rise, tz_cet)}, tramonto {hm(sset, tz_cet)} (CET)"]
    else:
        lines = [f"Prague astronomical clock",
                 f"Roman numerals ({roman_lbl}): {hm(t, tz_cet if roman_lbl == 'CET' else None)}",
                 f"Old Bohemian time: {bohem:.1f} h since sunset",
                 (f"Unequal hour: {int((H + a) / (2 * a) * 12) + 1} of the day" if abs(H) < a else "Night"),
                 f"Sun in {sign} · Moon in {msign}",
                 f"Moon {'waxing' if wax else 'waning'}, {ill}% lit",
                 f"Prague today: sunrise {hm(rise, tz_cet)}, sunset {hm(sset, tz_cet)} (CET)"]
    return '\n'.join(lines)


def draw_info_cache(t, cfg):
    surf = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)
    return draw_clock(cairo.Context(surf), 100, t, cfg)


# ---------------------------------------------------------------- astrolabe
STARS = [('Alpheratz', 2.1, 29.09), ('Schedar', 10.13, 56.54), ('Hamal', 31.79, 23.46), ('Algol', 47.04, 40.96),
         ('Aldebaran', 68.98, 16.51), ('Rigel', 78.63, -8.2), ('Capella', 79.17, 46.0), ('Betelgeuse', 88.79, 7.41),
         ('Sirius', 101.29, -16.72), ('Castor', 113.65, 31.89), ('Procyon', 114.83, 5.22), ('Pollux', 116.33, 28.03),
         ('Regulus', 152.09, 11.97), ('Dubhe', 165.93, 61.75), ('Denebola', 177.26, 14.57), ('Spica', 201.3, -11.16),
         ('Alkaid', 206.89, 49.31), ('Arcturus', 213.92, 19.18), ('Alphecca', 233.67, 26.71), ('Rasalhague', 263.73, 12.56),
         ('Vega', 279.23, 38.78), ('Altair', 297.7, 8.87), ('Deneb', 310.36, 45.28), ('Markab', 346.19, 15.21)]
CITIES = {'praga': ('Praga' if IT else 'Prague', 50.09, 14.42), 'milano': ('Milano' if IT else 'Milan', 45.46, 9.19),
          'roma': ('Roma' if IT else 'Rome', 41.90, 12.50), 'londra': ('Londra' if IT else 'London', 51.51, -0.13),
          'parigi': ('Parigi' if IT else 'Paris', 48.86, 2.35), 'berlino': ('Berlino' if IT else 'Berlin', 52.52, 13.40),
          'new_york': ('New York', 40.71, -74.01)}


def _iso6709(c):
    """'+4154+01229' -> (41.9, 12.48)"""
    i = max(c.rfind('+'), c.rfind('-'))
    out = []
    for part, deg in ((c[:i], 2), (c[i:], 3)):
        sign, d = (-1 if part[0] == '-' else 1), part[1:]
        v = int(d[:deg]) + int(d[deg:deg + 2]) / 60 + (int(d[deg + 2:deg + 4]) / 3600 if len(d) > deg + 2 else 0)
        out.append(sign * v)
    return tuple(out)


def tz_place():
    """main city of the system time zone, from the tz database: offline and private"""
    tz = os.environ.get('TZ', '').lstrip(':')
    if not tz:
        try:
            tz = os.path.realpath('/etc/localtime').split('zoneinfo/', 1)[1]
        except IndexError:
            try:
                with open('/etc/timezone') as f: tz = f.read().strip()
            except OSError:
                tz = ''
    for tab in ('/usr/share/zoneinfo/zone1970.tab', '/usr/share/zoneinfo/zone.tab'):
        try:
            with open(tab) as f:
                for line in f:
                    p = line.split('\t')
                    if len(p) >= 3 and not line.startswith('#') and p[2].strip() == tz:
                        la, lo = _iso6709(p[1])
                        return {'name': tz.split('/')[-1].replace('_', ' '), 'lat': la, 'lon': lo, 'src': 'tz'}
        except OSError:
            pass
    return None


HERE_LABEL = 'Qui' if IT else 'Here'


def astro_place(cfg):
    c = cfg.get('city', 'here')
    if c == 'here':
        h = cfg.get('here') or tz_place()
        if not h: return CITIES['praga']
        return h['name'], max(1.0, min(89.0, float(h['lat']))), float(h['lon'])
    if c == 'custom':
        return cfg.get('name', '?'), max(1.0, min(89.0, float(cfg.get('lat', 50)))), float(cfg.get('lon', 14))
    return CITIES.get(c, CITIES['praga'])


def here_source(cfg):
    h = cfg.get('here') or {}
    if h.get('src') == 'geoclue':
        return 'posizione del sistema' if IT else 'system location'
    return 'dal fuso orario' if IT else 'from the time zone'


def draw_astro(cr, S, t, cfg):
    name, lat, lon = astro_place(cfg)
    sk = Sky(t, lat, lon)
    u = S / 400
    D = Dial(S / 2, S / 2, S * 0.37)
    rc, r2 = D.rc, S * 0.49
    rot = lambda ra: sk.lst - ra
    brass, ink = rgb('#c49a45'), rgb('#3a2a08')

    # mater with the hour limb
    circle(cr, D.cx, D.cy, r2); fill(cr, brass)
    circle(cr, D.cx, D.cy, r2 - 1.5 * u); stroke(cr, rgb('#7d5c1c'), 2.5 * u)
    circle(cr, D.cx, D.cy, rc + 3 * u); stroke(cr, ink, 1 * u)
    for a in range(0, 360, 5):
        cr.move_to(*D.at(rc + 3 * u, a)); cr.line_to(*D.at(rc + (12 if a % 15 == 0 else 7) * u, a)); stroke(cr, ink, 1 * u)
    for h in range(24):
        text(cr, ROMAN[h % 12], *D.at(rc + 24 * u, h * 15), 13 * u, ink, angle=h * 15)
    # plate (tympan) for the latitude
    cr.save(); circle(cr, D.cx, D.cy, rc); cr.clip()
    circle(cr, D.cx, D.cy, rc); fill(cr, rgb('#efe6cf'))
    poly(cr, [D.xy(*hor_to_eq(A, 0, lat)) for A in range(0, 361, 3)], True); fill(cr, rgb('#e4d6ae'))
    plate = rgb('#5a4a2a', 0.8)
    for h in range(10, 90, 10):
        poly(cr, [D.xy(*hor_to_eq(A, h, lat)) for A in range(0, 361, 3)], True); stroke(cr, plate, 0.7 * u)
    for A in range(0, 360, 15):
        poly(cr, [D.xy(*hor_to_eq(A, h, lat)) for h in range(0, 91, 3)]); stroke(cr, plate, 0.6 * u)
    poly(cr, [D.xy(*hor_to_eq(A, -18, lat)) for A in range(0, 361, 3)], True); stroke(cr, plate, 0.8 * u, [4 * u, 3 * u])
    for dec in (EPS, 0.0):
        circle(cr, D.cx, D.cy, D.r(dec)); stroke(cr, ink, 1.1 * u)
    cr.move_to(D.cx, D.cy - rc); cr.line_to(D.cx, D.cy + rc); stroke(cr, ink, 0.8 * u)
    cr.move_to(D.cx - rc, D.cy); cr.line_to(D.cx + rc, D.cy); stroke(cr, ink, 0.6 * u)
    poly(cr, [D.xy(*hor_to_eq(A, 0, lat)) for A in range(0, 361, 3)], True); stroke(cr, rgb('#2f5fb0'), 1.6 * u)
    z = D.xy(lat, 0)
    text(cr, '+', z[0], z[1], 14 * u, ink, bold=False, family='DejaVu Sans')
    text(cr, f"{name.upper()} {lat:.1f}°".replace('.', ',' if IT else '.'), D.cx, D.cy + D.r(-EPS + 6), 9 * u, ink)

    # rete: ecliptic ring and star pointers
    circle(cr, D.cx, D.cy, rc - 1.5 * u); stroke(cr, rgb('#9b7428', 0.95), 3 * u)
    ex, ey, er = ecliptic_circle(D, rot)
    for k in range(4):   # struts
        a = rot(0.0) + 45 + 90 * k
        cr.move_to(*D.at(D.r(0) * 0.25, a)); cr.line_to(*D.at(rc - 2 * u, a)); stroke(cr, rgb('#9b7428', 0.8), 1.6 * u)
    w = 0.075 * er
    ring = zodiac_ring(cr, D, rot, w, rgb('#b8913c', 0.85), rgb('#5a3f0a'), rgb('#2a1a00'), u)
    for nm, ra, dec in STARS:
        p = D.xy(dec, rot(ra))
        if math.hypot(p[0] - D.cx, p[1] - D.cy) > rc: continue
        a = screen_ang((D.cx, D.cy), p)
        q = (p[0] - 6 * u * sin(a), p[1] + 6 * u * cos(a))
        cr.move_to(*p); cr.line_to(q[0] - 2 * u * cos(a), q[1] - 2 * u * sin(a)); cr.line_to(q[0] + 2 * u * cos(a), q[1] + 2 * u * sin(a))
        cr.close_path(); fill(cr, rgb('#9b7428'))
        circle(cr, p[0], p[1], 1.8 * u); fill(cr, rgb('#8a1f12'))
        if S >= 420:
            text(cr, nm, p[0] + 4 * u, p[1] - 5 * u, 7.5 * u, rgb('#7a1f12'), bold=False, family='DejaVu Sans', align='l')
    cr.restore()

    # rule through the Sun, Moon, Sun
    sp = on_ring(ring, ecl_xy(D, rot, sk.lam), w)
    a = screen_ang((D.cx, D.cy), sp) / R
    cr.move_to(*D.at(r2 - 4 * u, a + 180)); cr.line_to(*D.at(r2 - 4 * u, a)); stroke(cr, rgb('#5b3f0d', 0.85), 5 * u)
    cr.move_to(*D.at(r2 - 4 * u, a + 180)); cr.line_to(*D.at(r2 - 4 * u, a)); stroke(cr, rgb('#d9b25a'), 1 * u)
    mp = ecl_xy(D, rot, sk.mlam, sk.mbet)
    if math.hypot(mp[0] - D.cx, mp[1] - D.cy) < rc:
        moon_ball(cr, mp[0], mp[1], 6 * u, sk.elong, screen_ang(mp, sp))
    sun_disc(cr, sp[0], sp[1], 6.5 * u)
    circle(cr, D.cx, D.cy, 4.5 * u); fill(cr, rgb('#7d5c1c'))
    return sk


def astro_info(t, cfg):
    name, lat, lon = astro_place(cfg)
    sk = Sky(t, lat, lon)
    sA, sh = eq_to_hor(sk.sdec, sk.H_sun, lat)
    mA, mh = eq_to_hor(sk.mdec, sk.H_moon, lat)
    rise, noon, sset = sk.sun_times()
    solar = (sk.H_sun / 15 + 12) % 24
    sol = f"{int(solar):02d}:{int(solar % 1 * 60):02d}"
    ill = round(sk.illum() * 100)
    if IT:
        return '\n'.join([f"Astrolabio · {name} ({lat:.2f}°, {lon:.2f}°)",
                          f"Ora solare vera: {sol} · ora siderale {sk.lst / 15:.2f} h",
                          f"Sole: altezza {sh:+.1f}°, azimut {sA:.0f}° · in {SIGN_NAMES[int(sk.lam // 30)]}",
                          f"Luna: altezza {mh:+.1f}°, azimut {mA:.0f}° · illuminata al {ill}%",
                          f"Alba {hm(rise)}, mezzogiorno vero {hm(noon)}, tramonto {hm(sset)} (ora di questo PC)"])
    return '\n'.join([f"Astrolabe · {name} ({lat:.2f}°, {lon:.2f}°)",
                      f"Apparent solar time: {sol} · sidereal time {sk.lst / 15:.2f} h",
                      f"Sun: altitude {sh:+.1f}°, azimuth {sA:.0f}° · in {SIGN_NAMES[int(sk.lam // 30)]}",
                      f"Moon: altitude {mh:+.1f}°, azimuth {mA:.0f}° · {ill}% lit",
                      f"Sunrise {hm(rise)}, solar noon {hm(noon)}, sunset {hm(sset)} (this computer's time)"])


# ---------------------------------------------------------------- Gleason map (azimuthal equidistant, north pole centred)
_LAND = None


def land():
    """Natural Earth coastlines, long segments densified so they bend correctly once projected"""
    global _LAND
    if _LAND is None:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'land.json')) as f:
                rings = json.load(f)['land']
        except (OSError, ValueError, KeyError):
            rings = []
        _LAND = []
        for ring in rings:
            out = []
            for i, (x1, y1) in enumerate(ring):
                x2, y2 = ring[(i + 1) % len(ring)]
                out.append((y1, x1))
                dl = x2 - x1; n = int(max(abs(dl), abs(y2 - y1)) // 3)
                if n > 1 and (abs(dl) < 180 or (y1 < -89 and y2 < -89)):
                    out += [(y1 + (y2 - y1) * k / n, x1 + dl * k / n) for k in range(1, n)]
            _LAND.append(out)
    return _LAND


def dest(lat, lon, brg, d):
    f, b, c = lat * R, brg * R, d * R
    f2 = math.asin(sin(f) * cos(c) + cos(f) * sin(c) * cos(b))
    l2 = lon * R + atan2(sin(b) * sin(c) * cos(f), cos(c) - sin(f) * sin(f2))
    return f2 / R, s180(l2 / R)


def draw_gleason(cr, S, t, cfg):
    name, lat, lon = astro_place(cfg)
    sk = Sky(t, lat, lon)
    u = S / 400
    cx = cy = S / 2
    rm = S * 0.40                       # south pole on the rim
    # observer's meridian at the top, so the Sun turns clockwise like the hands of the dials
    xy = lambda la, lo: (cx + rm * (90 - la) / 180 * sin((lon - lo) * R), cy - rm * (90 - la) / 180 * cos((lon - lo) * R))
    g = (sk.lst - lon) % 360
    sub_sun = (sk.sdec, s180(sk.sra - g)); sub_moon = (sk.mdec, s180(sk.mra - g))
    ink, sea = rgb('#4a3b15'), rgb('#d9e4e0')

    # 24-hour ring: the Sun's longitude reads apparent solar time at the observer
    circle(cr, cx, cy, S * 0.492); fill(cr, rgb('#efe3c2'))
    circle(cr, cx, cy, S * 0.492 - 1 * u); stroke(cr, rgb('#8a7440'), 2 * u)
    for h in range(24):
        th = h * 15
        text(cr, ROMAN[h % 12], cx + S * 0.455 * sin(th * R), cy - S * 0.455 * cos(th * R), 12 * u, ink, angle=th)
        a = (th + 7.5) * R
        cr.move_to(cx + (rm + 3 * u) * sin(a), cy - (rm + 3 * u) * cos(a)); cr.line_to(cx + (rm + 8 * u) * sin(a), cy - (rm + 8 * u) * cos(a))
        stroke(cr, ink, 1 * u)

    cr.save(); circle(cr, cx, cy, rm); cr.clip()
    circle(cr, cx, cy, rm); fill(cr, sea)
    for ring in land():
        poly(cr, [xy(la, lo) for la, lo in ring], True)
    fill(cr, rgb('#e8d9a8'))
    for ring in land():
        poly(cr, [xy(la, lo) for la, lo in ring], True)
    stroke(cr, rgb('#6b5a35'), 0.6 * u)
    # night and twilight: caps around the antisolar point
    anti = (-sk.sdec, s180(sub_sun[1] + 180))
    for rad, col in ((90, rgb('#28285a', 0.28)), (72, rgb('#0a0a28', 0.32))):   # Sun below 0° and below -18°
        poly(cr, [xy(*dest(anti[0], anti[1], b, rad)) for b in range(0, 361, 3)], True)
        if 90 + anti[0] < rad:          # the cap holds the south pole, i.e. the whole rim
            circle(cr, cx, cy, rm + 2)
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD); fill(cr, col); cr.set_fill_rule(cairo.FILL_RULE_WINDING)
    # grid, tropics, equator
    grid = rgb('#50401a', 0.3)
    for la in range(-75, 90, 15):
        circle(cr, cx, cy, rm * (90 - la) / 180); stroke(cr, grid, 0.5 * u)
    for lo in range(0, 360, 15):
        cr.move_to(cx, cy); cr.line_to(*xy(-90, lo)); stroke(cr, grid, 0.5 * u)
    for la in (EPS, 0, -EPS):
        circle(cr, cx, cy, rm * (90 - la) / 180); stroke(cr, rgb('#a0521d'), 1.3 * u)
    for la in (90 - EPS, -(90 - EPS)):
        circle(cr, cx, cy, rm * (90 - la) / 180); stroke(cr, rgb('#a0521d'), 0.8 * u, [4 * u, 3 * u])
    # today's subsolar track
    poly(cr, [xy(*(lambda k: (k.sdec, s180(k.sra - (k.lst - lon))))(Sky(t + h * 3600, lat, lon))) for h in range(-12, 13)])
    stroke(cr, rgb('#e8b923'), 1.4 * u)
    cr.restore()
    circle(cr, cx, cy, rm); stroke(cr, rgb('#6b5a35'), 1.5 * u)

    o = xy(lat, lon)
    circle(cr, o[0], o[1], 3.5 * u); fill(cr, rgb('#c0392b'))
    if S >= 300:
        text(cr, name, o[0] + 6 * u, o[1], 9 * u, rgb('#c0392b'), family='DejaVu Sans', align='l')
    sp, mp = xy(*sub_sun), xy(*sub_moon)
    moon_ball(cr, mp[0], mp[1], 6 * u, sk.elong, screen_ang(mp, sp))
    sun_disc(cr, sp[0], sp[1], 6.5 * u)
    return sk


def gleason_info(t, cfg):
    name, lat, lon = astro_place(cfg)
    sk = Sky(t, lat, lon)
    g = (sk.lst - lon) % 360
    slo, mlo = s180(sk.sra - g), s180(sk.mra - g)
    sh = eq_to_hor(sk.sdec, sk.H_sun, lat)[1]
    ll = lambda la, lo: f"{abs(la):.1f}°{'N' if la >= 0 else 'S'} {abs(lo):.1f}°{'E' if lo >= 0 else ('O' if IT else 'W')}"
    state = ('giorno' if sh > 0 else 'crepuscolo' if sh > -18 else 'notte') if IT else ('day' if sh > 0 else 'twilight' if sh > -18 else 'night')
    if IT:
        return '\n'.join(["Mappa di Gleason (proiezione azimutale equidistante)",
                          f"Sole allo zenit in {ll(sk.sdec, slo)}",
                          f"Luna allo zenit in {ll(sk.mdec, mlo)}",
                          f"A {name}: {state} (Sole a {sh:+.1f}°)",
                          "Zona scura: notte · fascia: crepuscolo · linea gialla: percorso del Sole oggi"])
    return '\n'.join(["Gleason map (azimuthal equidistant projection)",
                      f"Sun overhead at {ll(sk.sdec, slo)}",
                      f"Moon overhead at {ll(sk.mdec, mlo)}",
                      f"{name}: {state} (Sun at {sh:+.1f}°)",
                      "Dark area: night · band: twilight · yellow line: the Sun's path today"])


# ---------------------------------------------------------------- layout shared by window and PNG export
GAP = 0.04


MODES = {'clock': ['clock'], 'astro': ['astro'], 'gleason': ['gleason'], 'both': ['clock', 'astro'],
         'all': ['clock', 'astro', 'gleason']}
DRAW = {'clock': draw_clock, 'astro': draw_astro, 'gleason': draw_gleason}
INFO = {'clock': clock_info, 'astro': astro_info, 'gleason': gleason_info}


def layout(cfg):
    """size of one face, the faces, and the window width and height"""
    S, faces = int(cfg.get('size', 360)), MODES.get(cfg.get('mode', 'clock'), ['clock'])
    L = int(S * len(faces) + S * GAP * (len(faces) - 1))
    return (S, faces, S, L) if cfg.get('stack') == 'v' else (S, faces, L, S)


def origin(cfg, i):
    S = int(cfg.get('size', 360)); o = i * S * (1 + GAP)
    return (0, o) if cfg.get('stack') == 'v' else (o, 0)


def paint(cr, cfg, t):
    S, faces, W, H = layout(cfg)
    for i, f in enumerate(faces):
        cr.save(); cr.translate(*origin(cfg, i))
        DRAW[f](cr, S, t, cfg)
        cr.restore()


def face_at(cfg, x, y):
    S, faces, W, H = layout(cfg)
    p = y if cfg.get('stack') == 'v' else x
    return faces[min(len(faces) - 1, int(p // (S * (1 + GAP))))]


# ---------------------------------------------------------------- config
CONF_DIR = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'orloj-widget')
CONF = os.path.join(CONF_DIR, 'config.json')
AUTOSTART = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'autostart', 'orloj-widget.desktop')
DEFAULTS = {'mode': 'clock', 'size': 360, 'city': 'here', 'roman': 'cet', 'stack': 'h', 'below': True, 'x': None, 'y': None,
            'name': 'Praga', 'lat': 50.09, 'lon': 14.42}


def load_conf():
    c = dict(DEFAULTS)
    try:
        with open(CONF) as f: c.update(json.load(f))
    except (OSError, ValueError):
        pass
    return c


def save_conf(c):
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(CONF, 'w') as f: json.dump(c, f, indent=2)


def set_autostart(on):
    if not on:
        if os.path.exists(AUTOSTART): os.remove(AUTOSTART)
        return
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    with open(AUTOSTART, 'w') as f:
        f.write('[Desktop Entry]\nType=Application\nName=Orloj widget\n'
                f'Exec={sys.executable} {os.path.abspath(__file__)}\nX-GNOME-Autostart-Delay=5\nNoDisplay=true\n')


# ---------------------------------------------------------------- the widget window
def run_widget(cfg):
    # Keeping a window below the others and on every workspace needs X11 hints: on Wayland
    # the widget runs through XWayland, which GNOME, KDE and the others all provide.
    os.environ.setdefault('GDK_BACKEND', 'x11')
    import gi
    gi.require_version('Gtk', '3.0'); gi.require_version('Gdk', '3.0')
    from gi.repository import Gtk, Gdk, GLib
    import cairo
    import signal

    win = Gtk.Window(title='Orloj')
    win.set_decorated(False); win.set_resizable(False)
    win.set_skip_taskbar_hint(True); win.set_skip_pager_hint(True)
    # DOCK: never takes focus, not in Alt+Tab, survives "show desktop"; with keep_below it sits under the windows
    win.set_type_hint(Gdk.WindowTypeHint.DOCK)
    win.set_accept_focus(False)
    scr = win.get_screen()
    if scr.get_rgba_visual() and scr.is_composited():
        win.set_visual(scr.get_rgba_visual())
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf
    css = Gtk.CssProvider(); css.load_from_data(b'window, .background { background-color: transparent; }')
    Gtk.StyleContext.add_provider_for_screen(scr, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    img = Gtk.Image()
    da = Gtk.EventBox(); da.set_visible_window(False); da.add(img); win.add(da)
    da.set_has_tooltip(True)
    da.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON1_MOTION_MASK)

    def refresh():
        # rendered with plain pycairo and handed to GTK as a PNG: no python3-gi-cairo needed
        S, faces, W, H = layout(cfg)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        paint(cairo.Context(surf), cfg, dt.datetime.now().timestamp())
        buf = io.BytesIO(); surf.write_to_png(buf)
        ld = GdkPixbuf.PixbufLoader.new_with_type('png'); ld.write(buf.getvalue()); ld.close()
        img.set_from_pixbuf(ld.get_pixbuf())
        return True

    def apply_size():
        S, faces, W, H = layout(cfg)
        img.set_size_request(W, H); win.resize(W, H)
        refresh()
        try:   # clicks pass through the transparent corners (needs python3-gi-cairo)
            rects, step = [], max(2, S // 60)
            for i in range(len(faces)):
                ox, oy = origin(cfg, i); r = S * 0.492
                for y in range(0, S, step):
                    yy = abs(y + step / 2 - S / 2)
                    if yy >= r: continue
                    hw = math.sqrt(r * r - yy * yy)
                    rects.append(cairo.RectangleInt(int(ox + S / 2 - hw), int(oy + y), int(2 * hw) + 1, step))
            win.input_shape_combine_region(cairo.Region(rects))
        except (ImportError, TypeError, KeyError):
            pass

    def on_tooltip(w, x, y, kb, tip):
        t = dt.datetime.now().timestamp()
        tip.set_text(INFO[face_at(cfg, x, y)](t, cfg))
        return True

    def set_and_save(**kw):
        cfg.update(kw); save_conf(cfg)
        if 'below' in kw: win.set_keep_below(cfg['below'])
        apply_size()

    def about(_):
        d = Gtk.AboutDialog(program_name='Orloj widget', version=__version__,
                            comments=('Orologio astronomico di Praga e astrolabio, mossi dal cielo vero.' if IT else
                                      'The Prague astronomical clock and an astrolabe, driven by the real sky.'),
                            website='https://github.com/alanbimbati/orloj-widget', license_type=Gtk.License.MIT_X11)
        d.run(); d.destroy()

    def menu_popup(ev):
        m = Gtk.Menu()

        def radio(label, active, cb, parent=m):
            it = Gtk.CheckMenuItem(label=label); it.set_draw_as_radio(True); it.set_active(active)
            it.connect('activate', lambda *_: cb()); parent.append(it)

        def sub(label):
            it = Gtk.MenuItem(label=label); s = Gtk.Menu(); it.set_submenu(s); m.append(it); return s

        for k in MODES:
            radio(T(k), cfg['mode'] == k, lambda k=k: set_and_save(mode=k))
        s = sub(T('stack'))
        for k in ('h', 'v'):
            radio(T(k), cfg.get('stack', 'h') == k, lambda k=k: set_and_save(stack=k), s)
        m.append(Gtk.SeparatorMenuItem())
        s = sub(T('size'))
        for k, v in (('small', 240), ('medium', 360), ('large', 480), ('huge', 640)):
            radio(f"{T(k)} ({v} px)", int(cfg['size']) == v, lambda v=v: set_and_save(size=v), s)
        s = sub(T('city'))
        nm, la, lo = astro_place(dict(cfg, city='here'))
        radio(f"{T('here')}: {nm} ({la:.1f}°, {here_source(cfg)})", cfg['city'] == 'here', lambda: set_and_save(city='here'), s)
        s.append(Gtk.SeparatorMenuItem())
        for k, (nm, la, lo) in CITIES.items():
            radio(f"{nm} ({la:.1f}°)", cfg['city'] == k, lambda k=k: set_and_save(city=k), s)
        radio(f"{T('custom')}: {cfg.get('name')} ({float(cfg.get('lat', 0)):.1f}°)", cfg['city'] == 'custom',
              lambda: set_and_save(city='custom'), s)
        s = sub(T('roman'))
        for k in ('cet', 'local'):
            radio(T(k), cfg['roman'] == k, lambda k=k: set_and_save(roman=k), s)
        m.append(Gtk.SeparatorMenuItem())
        it = Gtk.CheckMenuItem(label=T('below')); it.set_active(cfg['below'])
        it.connect('toggled', lambda w: set_and_save(below=w.get_active())); m.append(it)
        it = Gtk.CheckMenuItem(label=T('autostart')); it.set_active(os.path.exists(AUTOSTART))
        it.connect('toggled', lambda w: set_autostart(w.get_active())); m.append(it)
        it = Gtk.MenuItem(label=T('about')); it.connect('activate', about); m.append(it)
        it = Gtk.MenuItem(label=T('quit')); it.connect('activate', lambda *_: Gtk.main_quit()); m.append(it)
        m.show_all(); m.popup_at_pointer(ev)
        win._menu = m

    drag = {}   # window managers do not move docks, so the widget moves itself

    def on_press(w, ev):
        if ev.button == 1 and ev.type == Gdk.EventType.BUTTON_PRESS:
            x, y = win.get_position(); drag.update(dx=ev.x_root - x, dy=ev.y_root - y)
        elif ev.button == 3:
            menu_popup(ev)
        return True

    def on_motion(w, ev):
        if drag: win.move(int(ev.x_root - drag['dx']), int(ev.y_root - drag['dy']))
        return True

    def on_release(w, ev):
        if ev.button == 1 and drag:
            drag.clear(); x, y = win.get_position(); cfg.update(x=x, y=y); save_conf(cfg)
        return True

    da.connect('query-tooltip', on_tooltip)
    da.connect('button-press-event', on_press)
    da.connect('motion-notify-event', on_motion)
    da.connect('button-release-event', on_release)
    win.connect('destroy', Gtk.main_quit)

    win.show_all()
    win.stick(); win.set_keep_below(cfg['below'])
    if cfg.get('x') is not None: win.move(int(cfg['x']), int(cfg['y']))
    apply_size()
    GLib.timeout_add_seconds(10, refresh)

    # precise position from GeoClue when the system allows it (GNOME: Settings > Privacy > Location);
    # otherwise the time-zone city stays
    def located(src, res):
        try:
            win._geo = Geoclue.Simple.new_finish(res)
            loc = win._geo.get_location()
            cfg['here'] = {'name': HERE_LABEL, 'lat': round(loc.props.latitude, 3), 'lon': round(loc.props.longitude, 3), 'src': 'geoclue'}
            save_conf(cfg); refresh()
        except GLib.Error:
            pass
    try:
        gi.require_version('Geoclue', '2.0')
        from gi.repository import Geoclue
        Geoclue.Simple.new('orloj-widget', Geoclue.AccuracyLevel.CITY, None, located)
    except (ValueError, ImportError):
        pass
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, Gtk.main_quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
    Gtk.main()


def export_png(path, cfg, t):
    S, faces, W, H = layout(cfg)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(surf)
    paint(cr, cfg, t)
    surf.write_to_png(path)


def main():
    ap = argparse.ArgumentParser(description='Prague astronomical clock and astrolabe desktop widget')
    ap.add_argument('--mode', choices=list(MODES))
    ap.add_argument('--stack', choices=['h', 'v'], help='faces side by side or stacked')
    ap.add_argument('--size', type=int)
    ap.add_argument('--city', choices=['here'] + list(CITIES) + ['custom'])
    ap.add_argument('--lat', type=float, help='custom astrolabe latitude (northern hemisphere)')
    ap.add_argument('--lon', type=float, help='custom astrolabe longitude, east positive')
    ap.add_argument('--name', help='custom place name')
    ap.add_argument('--png', metavar='FILE', help='render once to a PNG and exit')
    ap.add_argument('--time', help='ISO time for --png, e.g. 2026-12-24T18:00+01:00')
    ap.add_argument('--version', action='version', version=__version__)
    a = ap.parse_args()
    cfg = load_conf()
    for k in ('mode', 'stack', 'size', 'city', 'lat', 'lon', 'name'):
        if getattr(a, k) is not None: cfg[k] = getattr(a, k)
    if a.lat is not None and a.city is None: cfg['city'] = 'custom'
    if a.png:
        t = dt.datetime.fromisoformat(a.time).timestamp() if a.time else dt.datetime.now().timestamp()
        export_png(a.png, cfg, t)
        return
    if any(getattr(a, k) is not None for k in ('mode', 'stack', 'size', 'city', 'lat')): save_conf(cfg)
    run_widget(cfg)


if __name__ == '__main__':
    main()
