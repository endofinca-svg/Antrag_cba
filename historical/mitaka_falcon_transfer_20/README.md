# Mitaka / Falcon storage and EC transfer experiment

Read Mitaka_Falcon_storage_transfer_v1.md for the audit, observation boundaries,
actual results, and limitations.

The primary experiment is n=512. It uses 20 independently generated Falcon keys
and one upstream public Mitaka test key under 20 independent noise realizations.
The 1024 parameter set is audited for storage layout only.

Original upstream sources and their provenance are under vendor/.
The three scalar EC numerical update functions are copied without modification;
only observation encoding, native FFT mapping, scheme validation and repeated
actual memory-copy likelihoods are adapted.

Run:

~~~bash
python -m pip install -r requirements.txt
python build.py --all
OPENBLAS_NUM_THREADS=1 python prepare_inputs.py --count 20
OPENBLAS_NUM_THREADS=1 python run_blind.py
OPENBLAS_NUM_THREADS=1 python run_blind.py --copies
python evaluate_results.py
python evaluate_results.py --folder results_copies
python write_report.py
python validate_artifacts.py
~~~

Decoding outputs are resumable: already-present result files are skipped.
Clean reference data is read only by preparation and post-output evaluation.
The compiled adapter contains experimental I/O, reconstruction, and functional
checks. Upstream cryptographic numerical code remains unchanged. The Mitaka
parameter header is switched to its upstream 512 branch for the main batch.

This is a software bit-flip simulation and an implementation-specific transfer
test, not a physical cold-boot experiment or a population-level Mitaka estimate.

provenance/ contains the original Antrag numerical source for independent AST
and byte comparisons only. It is not imported by the transfer decoder.
The reproducibility archive omits compiled shared libraries and temporary build
source copies; build.py recreates them from the included pinned vendor sources.
