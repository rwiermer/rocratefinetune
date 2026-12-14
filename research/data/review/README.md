# Independent review of 188 dataset descriptions

Each reviewer should work separately on a fresh copy of projects.csv without consulting model predictions or catalogue tags. Use only the title and abstract to assign one domain and one principal method. The URL provides provenance. Use unknown if several options are equally plausible, the text is insufficient or no option fits. Enter your reviewer identifier and a short rationale. Keep all records and the four source columns unchanged. Save your complete copy as UTF-8 CSV.

## Domains

biology, social science, physics and chemistry, engineering, computer science, business, games, ecology, transport, economics, earth science, astronomy, health, unknown

Prefer the research subject to the software used. Health covers patient care and public health. Ecology covers populations, habitats and biodiversity. Biology covers other living systems. Finance and national markets fall under economics, while company operations and marketing fall under business. Use transport for mobility and traffic. Use earth science for climate and physical geography. Use unknown for ambiguous boundaries.

## Methods

classification, regression, clustering, field observation, simulation, trend analysis, index calculation, data compilation, survey, unknown

Use the method explicitly described or clearly entailed. Class prediction uses discrete target categories. Regression estimates a numerical target. Clustering discovers groups without labelled classes. A class column alone does not establish a classification task. A survey here means collecting responses, not every study named a survey. Do not infer a trend analysis from the presence of timestamps. If several tasks are listed with no primary task, use unknown. A rationale should identify the deciding phrase or state why the field lacks evidence.

## Review process

An analyst can compare two completed copies using `python -m research.corpus.adjudicate`. Only independently agreed fields enter the separate review scores. Resolve disagreements separately with supporting evidence. The software checks distinct reviewer IDs but cannot verify the independence of the reviewers.
