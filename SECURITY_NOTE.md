# Security note: making the portal ready for a real ministry

Written by Muhammad Hariz for the ATA AI Advisory Portal. "Now" is what the code does today. "Before go-live" is what I would still do. Page numbers are printed page numbers in the JDN public sector AI guideline (2025) and the MOSTI AIGE guideline (2024).

**1. Data residency**

*Now:* the PDFs' text, the search index, the accounts and the log stay in one PostgreSQL database on our own machine. Search runs there too. With Ollama, which is the main setup, the answers are written on our own machine as well, so nothing leaves it. A cloud model is optional. Then the question and up to 10 pages are sent out, never a whole file. On a free tier such as Gemini's the provider may use that content to improve its products, so it is only fine here because the documents are public.

*Before go-live:* no free tier and no overseas model for anything that isn't public. I would run the model on the ministry's own servers or an approved government cloud, following Arahan Keselamatan and the public sector cloud circular PKPA 1/2021 (JDN p. 39). Classified documents should not go into this portal unless the ministry's security officer approves it. The model is a setting, so the move does not need new code.

**2. Access control**

*Now:* two roles, checked in the API on every request and not only on the screens. Passwords are stored as salted scrypt hashes. A session ends after 8 hours, and five wrong passwords lock the account for 15 minutes. Anyone who signs up is always a public user. The ports are only open to the machine itself.

*Before go-live:* sign-in through the ministry's own identity system with a second factor for admins, HTTPS, access per document or department, a review of admin accounts every few months, and a penetration test. JDN asks for security by design and privacy by design (p. 59).

**3. Audit trail**

*Now:* every question is logged with the user, time, answer, sources, model and outcome, refusals and errors included. Only an admin can read or export it, and the portal has no button or route to change it. JDN asks agencies to keep logs of how the AI system operates (p. 70).

*Before go-live:* also log uploads, deletions, sign-ins and log exports, which is a gap today. Copy the log to storage that even a database admin can't edit, and send alerts for odd patterns such as many refusals from one account.

**4. Personal data**

*Now:* IC numbers, phone numbers and emails are masked before the text reaches the model or the log. Requests for someone's personal data are refused. Names and addresses are not caught, and personal data inside an uploaded PDF is not masked in the index.

*Before go-live:* check each document for personal data before upload, tell users what is logged and why, set a retention period (I would start with 12 months and confirm it with the records officer), and delete on schedule. The PDPA is written for commercial transactions (AIGE p. 59) and does not bind the federal and state governments, but I would follow its principles anyway, because JDN expects agencies to protect personal data through its whole life (p. 47).

**5. AI risks that remain**

The page number comes from a quote that code finds in the document, so a made-up source can't be shown. The model can still misread a real quote. Officers should open the page before they act on an answer, and a person should decide every purchase. A PDF could also hide instructions for the model. The prompt tells it to ignore them and only admins can upload, but that lowers the risk and does not remove it.
