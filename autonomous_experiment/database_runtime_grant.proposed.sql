-- Scope approved and applied on 2026-12-26. Credential remains a placeholder in
-- source. Never commit a populated copy or rerun this against an existing role.
CREATE ROLE investment_runtime LOGIN PASSWORD '<GENERATED_PASSWORD>'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA investment_private TO investment_runtime;
GRANT SELECT, INSERT, UPDATE ON
    investment_private.sessions,
    investment_private.logs,
    investment_private.followup_studies,
    investment_private.followup_enrolments
    TO investment_runtime;
GRANT INSERT ON investment_private.events TO investment_runtime;
GRANT USAGE ON SEQUENCE investment_private.events_id_seq TO investment_runtime;
GRANT SELECT ON investment_private.preparation_bundles TO investment_runtime;
-- No DELETE, CREATE, other-schema grants, questionnaire grants, or changes to
-- default privileges. Data deletion remains a separate administrator operation.
