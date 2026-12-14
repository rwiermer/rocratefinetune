# Blind review of six public research repositories

Each reviewer should receive a separate copy of blind.csv and these instructions only. Use one stable reviewer identifier. Open the pinned URL per row, inspect the repository documentation, source and results without executing code, and fill reviewer, domain, method and rationale. Keep every other field unchanged. Record the source paths and line numbers supporting the labels and describe any ambiguity. Do not copy model predictions or infer results from a filename alone.

Choose the main research subject and the principal method for the overall study. Use unknown for an unsupported value, equally plausible alternatives, or a method or subject outside the vocabulary. A technique used only in one supplemental plot need not be the study's principal method.

Domains include biology, social science, physics and chemistry, engineering, computer science, business, games, ecology, transport, economics, earth science, astronomy, health and unknown.

Methods include classification, regression, clustering, field observation, simulation, trend analysis, index calculation, data compilation, survey and unknown.

Return the completed CSV independently. The maintainer can score agreed fields with python -m research.corpus.project_review first.csv second.csv agreement.json from the release directory. The script reports disagreements separately. Agreement on unknown leaves the field unscored. Reviewer identity checks rely on self-reported identifiers.
