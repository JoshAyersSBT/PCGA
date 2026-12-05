# PCGA 0.22.11 optical series classification

The classifier groups numbered optical discs by title, season, and media type.
It compares the extracted videos' durations with a catalog of episodes and
publishes a season when it finds one complete assignment in disc order.
The existing automatic-confidence setting also applies. Incomplete sets,
conflicting episode assignments, and destination collisions stay in review.
Confirmed movie discs continue through the existing review workflow.

John Adams (2008) on Blu-ray provides a regression case. The three discs contain
episodes 1–2, 3–5, and 6–7 respectively. PCGA uses the format, whole-disc set,
and measured file durations to distinguish episodes from the bonus titles.
[HBO episode guide](https://www.hbomax.com/aw/en/show/6437fc79-b0cf-4a1f-8fc0-f214c8c060d7/s1/e1-join-or-die/bbc38413-a251-44af-a952-f9d8dc3bb898)
· [Blu-ray disc contents](https://catalog.spokanelibrary.org/catalog/Record/8fe0c185-2460-4e42-8a67-e35eb822bde0)

Publication stages hard links on the TV library's filesystem, then commits the
season directory. Bonus media stays with its source-disc folders, and the
publication receipt allows a retry to finish retiring the staging links.
Destinations on a different filesystem stay in review.

```sh
sudo bash upgrade_to_v0.22.11.sh --check
sudo bash upgrade_to_v0.22.11.sh
sudo /usr/local/sbin/pcga-classify --optical-series-only --no-move
sudo /usr/local/sbin/pcga-classify --optical-series-only
```
