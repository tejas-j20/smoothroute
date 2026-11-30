# Results: figures and tables for the review and the paper

## Run it
```
pip install -r requirements.txt
python results.py ../data                                   # one CSV per trip in ../data
python results.py ../data --survey ../data/survey/walk.csv  # adds the position-error figure
```
Figures go to `figures/` (PNG, 200 dpi, ready for slides and the paper) and tables to `tables/` (CSV).
The console also prints the key numbers as plain sentences.

Try it first on made-up data: `python make_demo_data.py demo_data` then
`python results.py demo_data --survey demo_data/survey/walk.csv --out demo_out`.
The demo data is synthetic. Never use its numbers or figures in your slides or paper.

## What to record
* At least 5 trips and 30 marked bumps in total (more is better), tapped by a passenger.
* Two or more speeds, and ideally two vehicles (for example scooter and car).
* The same road more than once, so that spots get confirmed by several trips.
* One or two trips with the phone in the hand, to show why mounting matters.
* One survey walk: walk the route slowly and tap while standing at each bump (accurate positions).
* Put the phone model, how it was placed and the vehicle in the "This ride" form every time.

## Which figure supports which claim
| Figure or table | Claim it supports |
|---|---|
| Table 1 (trips) | The experimental setup: trips, distance, vehicles, number of marked bumps |
| Fig 1 (example trip) | What the detector does on real data |
| Fig 2, Table 2 (detection rate against false alarms) | The detection quality, with a 95% confidence interval |
| Fig 3, Table 3 (peak strength against speed) | Speed changes how big a bump looks, so dividing by speed helps (or does not) |
| Fig 4 (by speed band) | The detection works across speeds |
| Fig 5 (by bump type) | Different bumps have different strengths, which supports severity grading |
| Fig 6, Table 4 (mounting) | A mounted phone gives better results than a hand-held one |
| Fig 7, Table 5 (clustering) | Merging reports gives one spot per bump, and repeat trips confirm spots |
| Fig 8 (position error) | How accurately the map places a bump |

## How the numbers are defined
* **Detection rate (recall):** marked bumps found / marked bumps.
* **False alarms per km:** detections with no marked bump / distance travelled.
* **Precision:** found / (found + false alarms).
* A bump counts as found if the app detected one up to 2 s before the tap or 0.5 s after it, one detection per mark.
* The tables compare thresholds at the same false-alarm budget (default 2 per km), so the two measures are compared fairly.
* The confidence interval is the Wilson 95% interval for a proportion.
