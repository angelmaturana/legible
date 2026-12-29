# Guided legal review

**Purpose:** help the owner and author prepare legal information from verified facts and the actual site implementation. This is not legal advice, a compliance opinion or a guarantee that every applicable duty has been identified.

## 1. Run the source inventory

From the project root:

```bash
python3 legible/check_site.py --legal-review
```

The command reports:

- availability of the existing identity/contact fields in `src/data/site.json`;
- the review and publication state of the legal notice, privacy policy and cookie policy;
- code indicators on published pages, shared partials/layout and static assets for forms, browser storage/cookies, analytics, tag managers, maps, video embeds, advertising pixels, forms providers, marketing email, payment providers, chat widgets and external resources.

The report is an inventory of source indicators. It does not execute the website, inspect server-side code or provider dashboards, inspect network traffic, or determine the exact data flow. No match is not proof of absence. A plain external link is not evidence that the linked provider is embedded or receives data while the page is viewed.

The text inventory uses the same plain-text layout as the build, validator and readiness reports. See [`REPORTING.md`](REPORTING.md) for its rules.

## 2. Establish the responsible party

Confirm directly with the owner:

- the real individual/entity responsible for the site and, where relevant, the data controller;
- legal form and jurisdiction;
- legal/trading name and public/legal contact route;
- address and registration/tax details only when applicable;
- any joint controller, representative or other responsible party where applicable.

The inventory labels legal information availability as `full`, `minimal` or `pending`. It describes availability only; it does not decide which details the law requires. Keep identity facts in the existing `site.json` fields; do not create a second legal profile or duplicate source of truth.

## 3. Map actual data practices

For each real feature or business workflow, establish:

1. purpose and operation;
2. data subjects and categories of personal data;
3. how the data is collected (directly, automatically or from another source);
4. applicable lawful basis, separately for each purpose;
5. recipients, processors and service providers;
6. storage/access locations and international transfers, if any;
7. retention period or defensible retention criterion;
8. security measures that are actually implemented and can be evidenced;
9. rights request channel, handling process and relevant authority;
10. special rules for children, sensitive data or regulated sectors, when applicable.

Never guess a lawful basis, retention period, data recipient, security measure or transfer status. Avoid blanket statements such as “we do not share data” or “we make no international transfers” without checking every relevant provider and workflow.

## 4. Review forms, cookies and third parties

Check deployed behaviour and owner/provider information, not just source files. Consider:

- HTML forms, external form handlers, CRM and anti-spam;
- cookie, local-storage, session-storage and similar technologies;
- analytics, tag managers, advertising pixels and marketing tools;
- embedded maps, video, social content, chat and booking widgets;
- payment and checkout providers;
- hosting, server logs, backups, CDN/DNS, email delivery, security and monitoring services.

For cookie inventory, record the actual name/key, provider, purpose, category, duration, whether it is necessary, when it loads and the user's available controls. Verify any consent mechanism in the deployed site; Legible does not supply a native consent manager.

For privacy disclosures, distinguish an external link that loads only after a click from a script, iframe, image, stylesheet or widget requested while the page is viewed. Confirm who receives data and when.

### Contact channels run by third parties

WhatsApp and external booking, ordering, registration or demo services receive what a visitor writes or books there. The inventory lists each one the site links to (`whatsapp_e164`, `booking_url`, `order_url`, `registration_url`, `demo_url`) and whether the privacy policy names it; the drafts have a section for them. Name each channel, say what the person shares by using it and that the provider's own terms apply, or remove the channel.

## 5. Evidence states

- **Provided/confirmed:** explicitly supplied or confirmed by the owner.
- **Read from source:** an indicator appears in a source file; verify that it is active and understand its effect.
- **Inferred:** a provisional interpretation; do not publish as fact.
- **Pending:** unknown or awaiting owner, provider or professional confirmation.

Record the source and what remains to be verified. A source indicator does not establish a legal conclusion.

## 6. Legal page publication workflow

The starter legal pages are retained in `src/pages/` as reusable drafts with `publish: false` and `legal_review: pending`. The starter `legal_nav` is empty so the footer does not link to unpublished drafts. The three page templates contain visible `[CONFIRM: ...]` and `SAMPLE COPY` markers and do not assert default facts about data collection, cookies, recipients, retention or security.

For each page that the owner decides is applicable:

1. Complete the page from confirmed facts and the actual deployed functionality.
2. Translate/adapt it to the site's chosen language and jurisdiction. The route may be translated too (`/aviso-legal/`, `/privacidad/`, `/cookies/`): rename the folder and keep its `legal_page` front matter, which is how the review finds the page. A single page that holds several of the texts lists every kind: `legal_page: legal-notice, privacy-policy, cookie-policy`.
3. Remove every `SAMPLE COPY` and `[CONFIRM: ...]` marker.
4. Set `updated: YYYY-MM-DD` to the real review date.
5. Set `publish: true`.
6. Set `legal_review: owner-reviewed` after the owner has checked the facts, or `professional-reviewed` only after a qualified legal professional has reviewed it.
7. Add its exact public route to `legal_nav`.
8. Run the build, technical validator, prepublication audit and `--legal-review` again.

If the owner determines that a particular page is not applicable, leave it excluded and record `legal_review: not-applicable`. Revisit that decision if the activity, functionality, audience, jurisdiction or law changes.

A page with `robots: noindex` is still publicly reachable but is excluded from search indexing. The starter legal pages retain `noindex` even when later published, so decide deliberately whether they should become indexable. `publish: false` excludes a draft from the generated site, not from the source repository.

## 7. Review-state vocabulary

| Front-matter value | Meaning |
|---|---|
| `pending` | No review decision yet. |
| `owner-reviewed` | The owner has checked factual accuracy and applicability; not professional legal review. |
| `professional-reviewed` | A qualified legal professional actually reviewed the page. |
| `not-applicable` | The owner has recorded that this specific page is not applicable. |

These markers record process state only. They do not prove compliance or replace a substantive review.
