# Start

The page every new tab opens to: [start.grahamhagenah.com](https://start.grahamhagenah.com).

The painting of the day hangs in the middle of the screen, as large as the window allows. It's meant to be a
quiet place to start from, nothing to scroll: on the left, the clock and today's focus, and at the foot something to
cook and, when Reddit sent you here, the way into Reddit; on the right, a little quieter, the weather, the moon, the trains and a quote. On a phone it's the
painting, then everything in a column under it. It's also where Reddit's homepage sends you: it took over from
reddit.grahamhagenah.com, which now redirects here.

- **Clock and date**, kept to the minute.
- **Today's focus**, a short list like reminders: type one and press Return to add it, tick it off when it's
  done, click its words to change them, and × to delete it. ▷ starts 25 minutes on one alone: it and the
  minutes left take the list's place, the rest of the page steps back, and the tab's title counts down. Past
  five open ones it suggests keeping it to a few; with all of them ticked off it says so and leaves you be.
  What isn't done carries on to the next day; what was ticked off is cleared the next morning. Kept in the
  browser, never sent anywhere, and the same in every open tab.
- **Weather** from [Open-Meteo](https://open-meteo.com) (no key needed): now, and today's high, low and chance
  of rain, with the rest of the week and the daylight under "This week". It's Somerville (02144) until another
  place is chosen: click the place's name to type a city or ZIP code, or use the browser's location, and this
  browser keeps it. The last forecast is kept too, so a new tab shows it instantly, and it's fetched again when
  it's over 15 minutes old.
- **Tonight's moon**: its phase, lit as it is tonight on a picture of the near side made from NASA's Lunar
  Reconnaissance Orbiter maps ([CGI Moon Kit](https://svs.gsfc.nasa.gov/4720), NASA's Scientific
  Visualization Studio).
- **Next trains and buses**, live from the [MBTA](https://www.mbta.com/developers/v3-api), around the commute
  (7–10am and 4–7pm) and a click away otherwise: the Red Line from Davis toward Ashmont and Braintree, the
  Green Line E from Medford/Tufts, and the 87 and 88 from Teele Square toward Davis, for the next hour.
  Medford/Tufts is where E trains start, so only the next one has a live time there; the rest are from the
  timetable and shown dimmer.
- **Something to cook today**: a breakfast, a lunch and a dinner from [NYT Cooking](https://cooking.nytimes.com),
  each a link to the recipe (opening it is on Cooking, with a subscription), with how long it takes; the meal
  coming up is a little brighter. Picked by the build from Cooking's breakfast, lunch and weeknight tags (their
  best-loved recipes, then their newest), only ones that say how long they take and are quick enough for the
  meal (45 minutes for breakfast, an hour for lunch, 75 for dinner), the same all day and not suggested again
  for 45 days. Kept in `cache/recipes.json` alongside the quotes.
- **Reddit**, under the recipes, only when Reddit sent you here (the address has `?reddit`, or a
  subreddit's `?r=name`; a new tab doesn't show it): a bar chart of time on Reddit each day this past week against the
  daily limit, from what the [Simple Reddit userscript](https://github.com/grahamhagenah/simple-reddit)
  records (on localhost, a labeled sample), with today's time, and a quiet search line back in: a single word
  opens that subreddit (`news` opens r/news), `u/name` a user, anything with spaces searches, and it says which
  as you type; `/` jumps to it. With the userscript, it's the only way into a subreddit or a Reddit search, and
  Reddit's homepage, Popular and All send you here. Going in takes a 10-second pause (counted only while the
  page is in view, and stopped by typing, Escape or Cancel), and past the userscript's daily limit the search
  closes until tomorrow. If the userscript's plain Reddit view stops being able to read Reddit's pages, a quiet
  line under the search says so. It steps back with the rest of the page while you're focusing on one thing.
- **Quote of the day** ([ZenQuotes](https://zenquotes.io)), the same all day and not repeated for months.

The painting is a public-domain work from the [Art Institute of Chicago](https://api.artic.edu/docs/)'s
essentials, hung in one of eleven historical frames photographed by
[The Met](https://www.metmuseum.org/about-the-met/policies-and-documents/open-access). Click it to look
closely: zoom, drag, with a timer.

## How it's built

`build.py` fetches the week's paintings and quotes and bakes them into `template.html`, so the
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
