from billing.config import Config


def _required_env(**overrides):
    env = {
        "MAIL_USER": "user",
        "MAIL_APP_PASSWORD": "password",
        "MAIL_FROM": "user@example.test",
        "REPORT_TO": "recipient@example.test",
        "GSHEET_ID": "spreadsheet-id",
        "UK_ACCOUNT": "123456789",
    }
    env.update(overrides)
    return env


def test_shouldUseBillingFolderByDefault():
    config = Config.from_env(_required_env())

    assert config.imap_folders == ("billing",)


def test_shouldAllowOverridingImapFolders():
    config = Config.from_env(_required_env(IMAP_FOLDERS="billing,Archive"))

    assert config.imap_folders == ("billing", "Archive")
