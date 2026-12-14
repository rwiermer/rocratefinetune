"""Optional required-check validation through roc-validator."""


def check(folder, offline=True):
    try:
        from importlib.metadata import version

        from rocrate_validator import services
    except ImportError as e:
        raise ValueError(
            "Install rocratefinetune[validator] for independent validation"
        ) from e
    result = services.validate(
        dict(
            rocrate_uri=str(folder.resolve()),
            profile_identifier="ro-crate-1.2",
            requirement_severity="REQUIRED",
            offline=offline,
        )
    )
    return dict(
        tool="roc-validator",
        version=version("roc-validator"),
        profile="ro-crate-1.2",
        severity="REQUIRED",
        offline=offline,
        valid=result.passed(),
        executed=len(result.executed_checks),
        skipped=len(result.skipped_checks),
        failed=len(result.failed_checks),
        issues=[str(i.message)[:450] for i in result.get_issues()[:10]],
    )
