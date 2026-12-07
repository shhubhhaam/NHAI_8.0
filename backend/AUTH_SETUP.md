# Authentication setup

The application uses Supabase Auth for credentials and `core.user_roles` for
server-assigned reviewer/admin permissions. The role selector on the sign-in
page is only a request: the API verifies the account's stored role before
granting access.

## Configure Supabase

1. Enable the Email provider in Supabase Authentication.
2. Set the project **Site URL** and add the frontend login URL to the
   Authentication **Redirect URLs** list (for local development, add
   `http://localhost:3000/login` and `http://127.0.0.1:3000/login`).
3. Set `SUPABASE_URL` and `SUPABASE_ANON_KEY` in the backend environment.
4. Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and
   `NEXT_PUBLIC_API_BASE` in `Project/frontend/.env.local`.
5. Keep `SUPABASE_SERVICE_ROLE_KEY` only in the backend environment. Never add
   it to a `NEXT_PUBLIC_` variable or commit it.
6. Apply the database migration from the backend directory:

   ```powershell
   python -m alembic upgrade head
   ```

7. Create the first administrator from the backend directory:

   ```powershell
   python -m scripts.bootstrap_supabase_admin
   ```

   The script prompts for the email and password; it does not print or store
   the password.

## Reviewer self-registration

Reviewers can choose **Create account** on the login page. If Supabase email
confirmation is enabled, they must verify their email and then sign in as a
reviewer; the API assigns the reviewer role to the UUID from the verified
Supabase session. The endpoint does not accept a user ID or role from the
browser, and it never changes an existing role. An unassigned account signing
in as an administrator is not automatically granted administrator access.

Provision additional administrator accounts privately through Supabase Auth
and an authorized database operator; assign their role in `core.user_roles`.
Never expose the service-role key or grant administrator access through the
public registration flow. Reviewers can create and manage only their own
projects and submissions. Administrators can inspect workspace records and
reviewed-item history, but write operations remain reviewer-only.

## Independent peer reviews

The peer-review workspace is separate from project ownership permissions:
reviewers use `/peer-review` for their own assigned DPRs, while administrators
use `/peer-review-admin` to verify qualifications, create assignments, and
monitor results. A reviewer must submit a qualification profile, be marked as a
retired government officer with at least 10 years of highway or bridge
experience, and be explicitly verified by an administrator before assignment.

Assignments are limited to two active packages per reviewer. The reviewer must
declare independence and report conflicts before source files are available.
Checklist decisions are saved against the assignment; `PASS` and `REVIEW`
outcomes require an evidence reference. Submitting the complete checklist locks
the review. These assignment-scoped endpoints do not grant access to upload,
extract, publish, or modify the project owner's DPR data.

Peer-review tables are introduced by migration
`0011_independent_peer_reviews`, which depends on
`0010_supabase_user_roles`. Apply it through the normal reviewed deployment
process before enabling these routes in a deployed environment.
