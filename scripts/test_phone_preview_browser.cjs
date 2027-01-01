'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium, webkit, devices } = require('playwright');

async function check(engine, device, origin, guestUrl, passwords, rating) {
  const browser = await engine.launch({
    channel: engine === chromium ? process.env.GUESTPULSE_TEST_CHROMIUM_CHANNEL : undefined,
  });
  try {
    // The parent test verifies the exact certificate over TLS. This isolated
    // browser context accepts the disposable loopback certificate.
    const page = await browser.newPage({ ...device, locale: 'en-US', ignoreHTTPSErrors: true });
    page.setDefaultTimeout(15000);
    await page.goto(guestUrl);
    await page.getByText('Villa Adriatic (fictional)', { exact: true }).waitFor();
    await page.locator(`input[name=rating][value="${rating}"]`).check();
    await page.getByRole('button', { name: 'Submit feedback' }).click();
    await page.getByText('Test counted in the local staff dashboard.', { exact: false }).waitFor();

    await page.goto(origin);
    async function login(username) {
      await page.getByLabel('Username').fill(username);
      await page.getByLabel('Password').fill(passwords[username]);
      await page.getByRole('button', { name: 'Sign in' }).click();
    }

    await login('demo_staff');
    const inbox = page.getByRole('region', { name: 'Feedback inbox' });
    const item = inbox.getByRole('listitem').filter({ hasText: `${rating} / 5` }).first();
    const assignee = item.getByRole('combobox', { name: /^Assigned staff for/ });
    await assignee.selectOption('demo_frontdesk');
    await item.getByRole('button', { name: 'Save assignment' }).click();
    await inbox.getByText('Assignment saved.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Sign out' }).click();

    await login('demo_frontdesk');
    await assignee.waitFor();
    assert.equal(await assignee.inputValue(), 'demo_frontdesk');
    const status = item.getByRole('combobox', { name: /^Status for/ });
    for (const value of ['in_progress', 'resolved']) {
      await status.and(page.locator(':enabled')).waitFor();
      await status.selectOption(value);
      const [saved] = await Promise.all([
        page.waitForResponse(response => response.request().method() === 'POST'
          && /\/inbox\/[a-f0-9]+$/.test(new URL(response.url()).pathname)),
        item.getByRole('button', { name: 'Save status' }).click(),
      ]);
      assert.equal(saved.status(), 200);
      await inbox.getByText('Status saved.', { exact: true }).waitFor();
    }
    await page.reload();
    await item.getByText('Status history', { exact: true }).click();
    await item.getByText(/Open → In progress · demo_frontdesk/).waitFor();
    await item.getByText(/In progress → Resolved · demo_frontdesk/).waitFor();
    assert.equal(await status.inputValue(), 'resolved');
    assert.equal(await assignee.inputValue(), 'demo_frontdesk');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.getByRole('button', { name: 'Sign out' }).click();
    console.log(`PASS ${engine.name()} phone viewport: guest form, staff assignment, two status changes and history after reload`);
  } finally {
    await browser.close();
  }
}

async function main() {
  const { origin, guestUrl, passwords } = JSON.parse(fs.readFileSync(0, 'utf8'));
  const base = new URL(origin);
  assert.equal(base.protocol, 'https:');
  assert.equal(base.hostname, '127.0.0.1');
  assert.equal(new URL(guestUrl).origin, base.origin);
  await check(chromium, devices['Pixel 7'], origin, guestUrl, passwords, 3);
  await check(webkit, devices['iPhone 13'], origin, guestUrl, passwords, 5);
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
