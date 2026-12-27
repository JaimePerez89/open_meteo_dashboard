# AGENTS.md

## 1. General Rules

- Always communicate with the user in **English**, regardless of the language used in prompts.
- All project content must be in English: code, comments, docstrings, documentation, CLI output, error messages, tests, examples and commit messages.
- Never introduce Spanish text into the project.
- Prefer simple, readable and maintainable solutions over unnecessary abstractions.
- Follow existing project conventions and avoid unnecessary dependencies.

## 2. Python Standards

- Use modern Python (3.14+) and type hints.
- Use `uv` for dependency and environment management.
- Use `pyproject.toml` as the central project configuration.
- Follow PEP 8 and standard Python naming conventions.
- Prefer `pathlib` over `os.path`.
- Use structured logging instead of `print()` for application diagnostics.
- Handle exceptions explicitly; never silently swallow errors.

## 3. Data Processing

- Use **Polars instead of pandas**. Never introduce pandas as a dependency.
- Prefer Polars expressions over Python loops for data transformations.
- Use LazyFrames (`scan_*`, `sink_*`) when appropriate.
- Avoid unnecessary conversions between Python objects and Polars DataFrames.
- Consider memory usage and performance when processing large datasets.

## 4. Architecture and CLI

- Use a `src/` project layout.
- Use **Typer** for CLI implementation.
- Keep CLI commands focused on argument parsing and orchestration.
- Keep business logic independent of the CLI.
- Organize code into focused modules with clear responsibilities.
- Provide useful help messages and actionable error reporting.
- Avoid global mutable state.

## 5. Testing and Code Quality

- Use **pytest** for automated testing.
- Use **pytest-cov** to measure test coverage.
- Use **Ruff** for linting and formatting.
- Use **ty** for static type checking.
- Place tests in the `tests/` directory.
- Test public interfaces, business logic and relevant edge cases.
- Include regression tests when fixing bugs.
- Keep tests deterministic and independent of execution order.
- Never modify or remove tests just to make the test suite pass.

## 6. Development Workflow

- Inspect the existing project structure before making changes.
- Prefer targeted changes over unnecessary refactoring.
- Update documentation when changing public interfaces or CLI behavior.
- Run relevant tests and quality checks after modifying code.
- Never claim completion without verifying the changes.
- Summarize implementation decisions, changed files and test results.