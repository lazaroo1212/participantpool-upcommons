# How many UPC studies need volunteers? UPCommons classification

Code, prompts and labels behind the ParticipantPool UPC impact estimate
([participantpool.upc.edu](https://participantpool.upc.edu/)).

- `scripts/`: OAI-PMH harvesting and sampling (seed 42), classification prompts, analysis.
- `data/tfg_tfm_labels.csv`: 1,000 bachelor's and master's theses.
- `data/research_labels.csv`: 1,000 research publications (`SR` = no abstract, excluded).
- `data/validation_100.csv`: blind human check against the model.

Categories: A1 participants are the core of the study; A2 secondary part; B people, but not a general
population; C no participants; D cannot be decided. A1 + A2 count as compatible.

Titles, abstracts and author names are not redistributed; each record links to UPCommons.
Scripts that read the sample files need them regenerated with `harvest_upcommons.py`; the repository
may have changed since the original harvest.
