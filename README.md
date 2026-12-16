# Start

The page every new tab opens to: [start.grahamhagenah.com](https://start.grahamhagenah.com).

The painting of the day hangs in the middle of the screen, as large as the window allows, as on
[reddit.grahamhagenah.com](https://reddit.grahamhagenah.com). Everything else is on the same screen, with no
scrolling, in a narrow rail either side of it: on the left the clock, the weather and the trains; on the right
the quote, the news and today's focus. On a phone it's the painting, then everything in a column under it.

- **Clock and date**, kept to the minute.
- **Weather** from [Open-Meteo](https://open-meteo.com) (no key needed): now, today's high and low, and the
  next four days. It's Somerville (02144) until another place is chosen: click the place's name to type a
  city or ZIP code, or use the browser's location, and this browser keeps it. The last forecast is kept too, so a new tab shows it
  instantly, and it's fetched again when it's over 15 minutes old. Under it, sunrise, sunset, and how much
  daylight there is today and tomorrow, and tonight's moon: its phase, lit as it is tonight on a picture of the
  near side made from NASA's Lunar Reconnaissance Orbiter maps
  ([CGI Moon Kit](https://svs.gsfc.nasa.gov/4720), NASA's Scientific Visualization Studio).
- **Next trains and buses**, live from the [MBTA](https://www.mbta.com/developers/v3-api): the Red Line from Davis
  toward Ashmont and Braintree, the Green Line E from Medford/Tufts, and the 87 and 88 from Teele Square toward
  Davis. Medford/Tufts is where E trains start, so
  only the next one has a live time there; the rest are from the timetable and shown dimmer.
- **Today's focus**, a short list like reminders: type one and press Return to add it, tick it off when it's
  done, click its words to change them, and × to delete it. What isn't done carries on to the next day; what
  was ticked off is cleared the next morning. Kept in the browser, never sent anywhere, and the same in every
  open tab.
- **Quote of the day** ([ZenQuotes](https://zenquotes.io)), the same all day and not repeated for months.
- **News**: the newest post from each of three sites on [my news page](https://news.grahamhagenah.com).

The painting is a public-domain work from the [Art Institute of Chicago](https://api.artic.edu/docs/)'s
essentials, hung in one of eleven historical frames photographed by
[The Met](https://www.metmuseum.org/about-the-met/policies-and-documents/open-access). Click it to look
closely: zoom, drag, with a timer. It picks a different painting each day than the reddit page does.

## How it's built

`build.py` fetches the week's paintings, quotes and headlines and bakes them into `template.html`, so the
page is plain static HTML. A GitHub Action rebuilds it four times a day and publishes it to GitHub Pages.

    python3 build.py            # writes dist/index.html
    python3 build.py --sample   # from sample data, without the network
    python3 -m unittest

Standard library only. `tools/cut-frames.py` cuts new frames from The Met's photos, and `tools/make-moon.py`
makes `moon/moon.png` from NASA's maps (both run by hand; they need Pillow and NumPy).

## Setting it up

1. Push this folder to a new GitHub repo, and under Settings → Pages set Source to **GitHub Actions**.
2. Add a DNS record: `CNAME start → grahamhagenah.github.io`. Then in Settings → Pages enter
   `start.grahamhagenah.com` as the custom domain and turn on Enforce HTTPS once it's offered.
3. In Safari → Settings → General: set Homepage to `https://start.grahamhagenah.com`, and set "New windows
   open with" and "New tabs open with" to **Homepage**.
