Contributing
============

Firstly, thank you all for taking the time to contribute.

The following section describes how you can contribute to the openapi-schema-validator project on GitHub.

Reporting bugs
--------------

Before you report
^^^^^^^^^^^^^^^^^

* Check whether your issue does not already exist in the `Issue tracker <https://github.com/python-openapi/openapi-schema-validator/issues>`__.
* Make sure it is not a support request or question better suited for `Discussion board <https://github.com/python-openapi/openapi-schema-validator/discussions>`__.

How to submit a report
^^^^^^^^^^^^^^^^^^^^^^

* Include clear title.
* Describe your runtime environment with exact versions you use.
* Describe the exact steps which reproduce the problem, including minimal code snippets.
* Describe the behavior you observed after following the steps, pasting console outputs.
* Describe expected behavior to see and why, including links to documentations.

Code contribution
-----------------

Prerequisites
^^^^^^^^^^^^^

Install `Poetry <https://python-poetry.org>`__ by following the `official installation instructions <https://python-poetry.org/docs/#installation>`__. Optionally (but recommended), configure Poetry to create a virtual environment in a folder named ``.venv`` within the root directory of the project:

.. code-block:: console

   poetry config virtualenvs.in-project true

Setup
^^^^^

To create a development environment and install the runtime and development dependencies, run:

.. code-block:: console

   poetry install

Use ``poetry run`` to run the commands below in the virtual environment.
You do not need to activate it or install the ``poetry shell`` plugin.

Static checks
^^^^^^^^^^^^^

CI runs static checks with `pre-commit <https://pre-commit.com/>`__.
The setup step installs pre-commit as a development dependency.

To turn on pre-commit checks for commit operations in git, enter:

.. code-block:: console

   poetry run pre-commit install

To run all checks on your staged files, enter:

.. code-block:: console

   poetry run pre-commit run

To run all checks on all files, enter:

.. code-block:: console

   poetry run pre-commit run --all-files

Pre-commit check results are also attached to your PR through integration with GitHub Actions.

Performance benchmark
^^^^^^^^^^^^^^^^^^^^^

The ``validate`` shortcut uses an internal compiled-validator cache. You can
adjust cache capacity with the
``OPENAPI_SCHEMA_VALIDATOR_COMPILED_VALIDATOR_CACHE_MAX_SIZE``
environment variable (default: ``128``).

To collect a local benchmark report for validation performance, run:

.. code-block:: console

   poetry run python benchmarks/run.py --output reports/benchmarks/current.json

To compare two benchmark reports and optionally fail on regressions, run:

.. code-block:: console

   poetry run python benchmarks/compare.py \
     --baseline reports/benchmarks/baseline.json \
     --candidate reports/benchmarks/current.json \
     --regression-threshold 5 \
     --fail-on-regression
