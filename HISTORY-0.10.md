# RO-Crate Finetune 0.10.0

Open report.html offline to compare four Qwen2.5 1.5B Instruct adapters. Start with balanced for human-reviewed experiments. The CLI still supports deterministic operation without a model.

## Results on unchanged cases

| Outcome | Expanded 0.9 | Balanced 0.10 |
|---|---:|---:|
| Model domain correct on UCI | 80/188 | 92/188 |
| Health and earth science combined | 31/62 | 44/62 |
| Other UCI domains | 49/126 | 48/126 |
| Model method correct on UCI | 32/143 | 37/143 |
| Grounded UCI domains, correct / wrong / missing | 34 / 20 / 134 | 44 / 19 / 125 |
| Grounded UCI methods, correct / wrong / missing | 8 / 1 / 134 | 22 / 2 / 119 |
| Grounded R project domains, known references | 11/21 | 12/21 |
| Raw false file accesses on 12 hard negatives | 3 | 7 |
| Grounded false accesses / missed real accesses on 24 probes | 0 / 2 | 0 / 0 |

The gains mainly recover familiar subjects. Among proposed values with known UCI references, 69.8% of grounded domains and 91.7% of grounded methods were correct. Only 63 of 188 domains received a grounded answer. For domain coverage the earlier small-corpus control still wins narrowly with 46 correct and 26 wrong. Keep the evidence check and approval step. Neither matching terms nor static code access establish actual execution or causality.

The scorer checks identical prompt hashes, labels, eligibility and rules. UCI areas and single tasks are proxies. Unknown references are unscored. The 30 R projects and 24 hard probes have been examined in earlier releases. Performance on these cases does not establish a deployment error rate. See scores.csv, domain-slices.csv, thresholds.csv and decisions.csv. The previous experiment and corpus notes are in HISTORY-0.9.md.

## Training and calibration

A stable hash of the project identifier reserved 303 examples from 276 project IDs for selection. The remaining 2,982 candidates fed shuffled batches of six access cases, seven prior semantic cases and 19 additional title cases. Smaller pools cycle, larger ones are resampled each epoch. Of those candidates 2,981 appeared by epoch five. The best development loss was 0.4487 at epoch five and rose to 0.4515 at epoch six. The trainer restores the best weights on the first non-improvement or after six epochs. The validation_loss key in balanced/loss.json refers to this development set. The original 154 calibration examples were excluded throughout training and checkpoint selection.

The three changes to sampling, training length and split were tested together with one seed. Their individual effects remain unknown. The rank-16 final projection LoRA, frozen feature computation, constrained loss and optimizer follow the previous release. Order, development IDs, weights and run hashes are under balanced/.

The primary policy uses the original calibration set. pilot/negative.jsonl adds 12 naturally occurring R test excerpts from four repositories, including overlapping lines. The target appears in an assertion, link or existence check, with no explicit content read or write for it in that window. These are calibration cases and cannot establish generalization. The model proposed four false operations. The original threshold blocked all four. Optimizing accepted count at 90% observed precision lowered the cutoff from 0.7545 to 0.5778 and admitted one wrong answer without adding any correct ones. pilot_report.py enforces a floor at the original cutoff for this negative-only update. policy-guarded.json has the same decisions as policy.json. Avoid the experimental policy-pilot.json for normal use. See pilot/access.csv.

## Project context pilot

Six additional repositories are pinned in pilot/projects.json with inventory counts, selected file hashes and exact line locations. The mix includes published outputs, report sources, simulated inputs and model specifications. Some projects lack deposited raw data or rendered outputs. The pilot compared a heading, selected README lines, then those lines plus up to four code or comment lines selected with modeling and domain keywords. These curated excerpts are an exploratory test of context, not automatic whole-project extraction. The raw model found zero of four provisional methods from headings and two with code. Correct raw domains fell from four of five to three. Grounding with code retained two domains and one method. See pilot/contexts.csv and pilot/summary.csv.

The provisional references were assigned from repository evidence before pilot inference. No independent reviewer has supplied labels. Give each reviewer only pilot/blind.csv and pilot/REVIEW.md. Run python project_review.py first.csv second.csv agreement.json to evaluate consensus and list disagreements. To verify source snippets, supply directories of GitHub ZIPs named OWNER__REPOSITORY.zip at the recorded revisions to python verify_pilot.py DIRECTORY. The notices in pilot/notices apply to upstream materials. Full repositories and model base weights are external.

## Run locally

Use a fresh Python 3.11+ environment from the extracted directory. The demo license and date are fictional.

```sh
sha256sum --quiet -c SHA256SUMS
python -m pip install --no-index dist/*.whl
python -m unittest -q
cratelearn audit dataset
python dashboard.py
python pilot_report.py
crateprep scan examples/stations --state ../demo-state
crateprep enrich --state ../demo-state
crateprep inspect --state ../demo-state
crateprep review --state ../demo-state --set license=CC0-1.0 --set datePublished=2026-01-01 --approve
crateprep build --state ../demo-state --output ../demo-crate
crateprep validate ../demo-crate
```

For optional local inference install the CPU stack and fetch the pinned base separately.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install transformers==4.52.4 peft==0.15.2 accelerate==1.7.0
python download.py large
crateprep scan examples/stations --state ../local-state
crateprep enrich --state ../local-state --base big --adapter balanced --cpu
crateprep inspect --state ../local-state
```

To retrain, work in a disposable copy. The first command downloads the R snapshots. Recomputing frozen features can produce minor numerical differences.

```sh
cratebench-holdout --cache snapshots --out ../rules
mv balanced shipped-balanced
for part in previous metadata compendia; do python features.py "$part"; done
python train.py balanced
python measure.py balanced
python pilot_eval.py
python pilot_report.py
python dashboard.py
```
