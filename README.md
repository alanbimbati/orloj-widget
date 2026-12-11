# Orloj widget: the Prague astronomical clock on your Linux desktop

A desktop widget with the astronomical dial of the **Prague Orloj**, a **planispheric
astrolabe** and **Gleason's map**, all driven by the real sky: Sun, Moon, zodiac and stars
move as they do in the sky right now.

![Clock, astrolabe and Gleason map, 11 December 2026, 15:30](screenshots/orloj-astrolabe.png)

*Italiano più sotto.*

## What it shows

**Prague clock** (dial built for Prague's latitude, 50.09°N, in stereographic projection like the original):

- blue sky (day), red-brown twilight (*AVRORA*, *CREPVSCVLVM*) and black night, bounded by the horizon and by the line where the Sun is 18° below it;
- the 12 **unequal hours** (black lines 1–12), the Roman ring (I–XII twice) and the outer **Old Bohemian ring** (1–24), turned so that 24 falls at today's sunset, as in Prague;
- the eccentric **zodiac ring** turning with sidereal time, the golden **Sun hand**, the **Moon** with its true phase, and the star pointer;
- as in the original clockwork, the Sun hand runs on Central European Time (no daylight saving): it reads the time on the Roman numerals. From the menu you can switch it to your computer's local time.

**Astrolabe**: a plate for your current location (see below) (almucantars every 10°, azimuths, horizon, twilight line), a rete with the ecliptic and 24 bright stars, and the rule through the Sun. The limb reads apparent solar time. Plates: Prague, Milan, Rome, London, Paris, Berlin, New York, or any place in the northern hemisphere.

**Where you are**: the astrolabe and the Gleason map follow your current location. With location services on (GNOME: Settings → Privacy → Location) the widget asks GeoClue. Otherwise it uses the main city of your time zone, from the tz database on your computer, offline and without sending anything. The Prague clock always stays in Prague.

**Gleason map** (azimuthal equidistant projection centred on the North Pole, as on Alexander Gleason's 1892 map): coastlines, the 24-hour ring, night and twilight, the points where the Sun and the Moon are overhead, and the Sun's path today. Your place is at the top, so the Sun turns clockwise like the hands of the two dials.

**Hover** over a face for a reading in words: time, Old Bohemian hour, unequal hour, Sun and Moon signs, Moon phase, sunrise and sunset, altitude and azimuth.

![At night, summer solstice](screenshots/night.png)

## Install

Needs Python 3, GTK 3 (PyGObject) and pycairo, which most desktops already have:

```sh
# Debian / Ubuntu / Mint / Pop!_OS
sudo apt install python3-gi python3-cairo gir1.2-gtk-3.0
# Fedora
sudo dnf install python3-gobject python3-cairo gtk3
# Arch
sudo pacman -S python-gobject python-cairo gtk3
```

Then:

```sh
git clone https://github.com/alanbimbati/orloj-widget
cd orloj-widget
./install.sh          # installs in ~/.local/share, adds it to the app menu and to autostart
./install.sh --remove # uninstalls
```

Or just run `./orloj-widget.py` without installing anything.

## Use

- **left button**: drag it where you like (the position is remembered);
- **right button**: clock, astrolabe, Gleason map, clock + astrolabe or all three; side by side or stacked; size, astrolabe plate, time on the Roman numerals, keep below windows, start at login.

Settings are in `~/.config/orloj-widget/config.json`. For a plate at your own place:

```sh
./orloj-widget.py --mode astro --lat 45.07 --lon 7.69 --name Torino
```

Render a PNG for any moment (no window needed):

```sh
./orloj-widget.py --png xmas.png --mode both --size 500 --time 2026-12-24T18:00+01:00
```

## Notes

- Works on GNOME, KDE Plasma, Xfce, Cinnamon, MATE and others. On Wayland it runs through XWayland (it sets that up by itself), because only X11 lets a window stay below the others and on every workspace.
- It redraws every 10 seconds and uses almost no CPU.
- Coastlines: Natural Earth (public domain).
- Accuracy: Sun about 0.01°, Moon about 0.3°. That's enough for a widget, but don't use it for navigation.
- The Old Bohemian hour count and unequal hours follow the dial geometry, so they shift with the seasons exactly as on the real clock.

---

## Italiano

Widget per il desktop Linux con il **quadrante astronomico dell'Orologio di Praga** e un
**astrolabio**, mossi dal cielo vero: Sole, Luna, zodiaco e stelle sono dove sono adesso.

- **Orologio**: giorno, aurora/crepuscolo e notte; 12 ore ineguali; anello romano; anello boemo con il 24 sul tramonto di oggi; anello dello zodiaco eccentrico; lancetta del Sole che, come nell'originale, segna l'ora dell'Europa centrale (senza ora legale) sui numeri romani; Luna con la fase vera.
- **Mappa di Gleason**: proiezione azimutale equidistante dal Polo Nord, con notte e crepuscolo, punti dove Sole e Luna sono allo zenit e percorso del Sole di oggi.
- **Astrolabio e mappa** seguono la posizione attuale (GeoClue se la localizzazione è attiva, altrimenti la città del fuso orario); l'orologio resta su Praga.
- **Astrolabio**: timpano per la tua latitudine, rete con eclittica e 24 stelle, regola sul Sole; il lembo segna l'ora solare vera.
- **Passando col mouse** compare la lettura in parole (ora, ora boema, ora ineguale, segni, fase lunare, alba e tramonto).
- **Tasto sinistro** per spostarlo, **destro** per il menu. Interfaccia in italiano se la lingua del sistema è l'italiano.

Installazione: `sudo apt install python3-gi python3-cairo gir1.2-gtk-3.0`, poi `./install.sh`.
Rimozione: `./install.sh --remove`.

## License

MIT
