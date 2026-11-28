# Setting up the submissions inbox (about 10 minutes, one time)

This connects the "List your game" form to a private Google Sheet and your email.
You do these steps yourself because they're signed in to your Google account.

1. **Check the account.** Go to https://sheets.new while signed in as
   **lauren@pinkhippostrategy.com**. If that address isn't a Google account
   (Google Workspace), stop and tell Claude. We'd use another Google account
   and set your Pink Hippo address as the reply-to instead.
2. **Name the sheet** `CBUS Mahj Submissions`. Keep it private; don't share it.
3. **Open the script editor:** menu **Extensions → Apps Script**. Delete the
   sample code, paste in everything from `Code.gs`, and click 💾 Save.
### What you're granting (and what you're not)
Google's permission screen will list two things. Tick both; the script won't work without them:
- **"See, edit, create and delete only the specific Google Sheets documents you use this app with"**,
  meaning this one sheet only. (If it says *all* your spreadsheets, the
  `@OnlyCurrentDoc` line at the top of Code.gs is missing; stop and re-paste.)
- **"Send email as you."** This is send-only: the script can't read, search or delete
  your mail. It only sends (a) review emails to you, and (b) a reply to a submitter
  **when you click Approve or Reject**. A stranger can't make it email anyone else.

Your Google password, Drive and inbox are not shared with the website. Visitors can
only add a row (max 30 a day) and see the approved, public fields. You can revoke
access anytime at myaccount.google.com → Security → Third-party connections.
Keep the sheet unshared: anyone you give edit access could also edit the script.

4. **Run setup once:** pick `setup` in the function dropdown at the top, click
   **Run**, and approve the permissions Google asks for. It needs to edit this
   sheet and send email as you. Google warns that the app "isn't verified"
   because it's your own script; click **Advanced → Go to (project)**.
5. **Publish it as a web app:** **Deploy → New deployment → ⚙ → Web app**.
   - Description: `CBUS Mahj inbox`
   - Execute as: **Me**
   - Who has access: **Anyone** (the website's visitors need to be able to send the form)
   - Click **Deploy** and copy the **Web app URL** (ends in `/exec`).
6. **Send Claude that URL.** Claude puts it in two places:
   - `SUBMIT_URL` in `index.html` (so the form posts to it)
   - `submissions_feed` in `config.json` as `URL?feed=approved` (so the weekly
     refresh picks up the games you approved)
7. **Test it:** submit a fake game on the site with your own email. You should get
   the review email; click **Approve**, then confirm, and you should get the
   "You're on the calendar" email. Then delete that test row from the sheet.

## If you edit Code.gs later
Use **Deploy → Manage deployments → ✏️ → Version: New version**. That keeps the
same URL. A brand-new deployment gets a new URL and the form would stop working.

## Limits
Free Google accounts can send ~100 emails a day from scripts (Workspace: 1,500).
Each submission uses 1, and each approve or reject uses 1 more.
