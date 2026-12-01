# v1.1.0

**3 user-facing changes**

## Highlights
- Render invoices as PDF
- VAT was rounded per line instead of per invoice
- Invoices now require an explicit currency

## Upgrade notes
- Invoices now require an explicit currency

## Security
- Shorten session lifetime to 30 minutes (`92544a5`)

## New features
- Render invoices as PDF (`d08c020`)
- Invoices now require an explicit currency **(breaking)** (`a7e1886`)

## Bug fixes
- VAT was rounded per line instead of per invoice (`a88eb5c`)

## Performance
- Cache customer search index (`4045980`)

## Reviewer checklist

| Commit | Risk | Why |
|---|---|---|
| `a7e1886` feat!: invoices now require an explicit currency | high | breaking change |
| `92544a5` security: shorten session lifetime to 30 minutes | high | touches invoicer/auth/session.py |
