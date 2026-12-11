import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test } from "@playwright/test";

const REPLAY_FIXTURE_PATH = path.resolve(
  __dirname,
  "..",
  "demo",
  "scenarios",
  "s1_pricing_overhaul",
  "replay_call1.json",
);

const VERIFY_AUDIT_SCRIPT = path.resolve(
  __dirname,
  "..",
  "scripts",
  "verify_audit.py",
);

test("S1 cached replay completes Gate (with HTTP 409 guard), Draft Review, and verified audit export", async ({
  page,
  request,
}) => {
  if (!fs.existsSync(REPLAY_FIXTURE_PATH)) {
    throw new Error(
      `Missing cached replay fixture at ${REPLAY_FIXTURE_PATH}. ` +
        "Record it first with a live free API key: python3 scripts/record_replay.py --scenario s1",
    );
  }

  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Know what changed. Decide what it means." }),
  ).toBeVisible();

  await page.getByLabel("Run in Cached Replay mode").check();
  await page.getByRole("button", { name: /▶ S1/ }).click();

  await page.waitForURL(/\/run\/[^/]+\/gate$/, { timeout: 30_000 });
  await expect(
    page.getByRole("heading", { name: "Strategic Stance Gate" }),
  ).toBeVisible();

  const urlMatch = page.url().match(/\/run\/([^/]+)\/gate$/);
  expect(urlMatch).not.toBeNull();
  const runId = urlMatch![1];

  const prematureSynth = await request.post(`/api/runs/${runId}/synthesize`);
  expect(prematureSynth.status()).toBe(409);
  const prematureBody = (await prematureSynth.json()) as {
    error: string;
    state: string;
  };
  expect(prematureBody.error).toBe("illegal_transition");
  expect(prematureBody.state).toBe("AWAITING_HUMAN_REVIEW");

  const signalsHeading = page.getByRole("heading", {
    name: /^Signals \(0 of \d+ decided\)$/,
  });
  await expect(signalsHeading).toBeVisible();
  const headingText = (await signalsHeading.textContent()) ?? "";
  const countMatch = headingText.match(/^Signals \(0 of (\d+) decided\)$/);
  expect(countMatch).not.toBeNull();
  const totalSignals = Number(countMatch![1]);
  expect(totalSignals).toBeGreaterThan(0);

  for (let idx = 0; idx < totalSignals; idx += 1) {
    const threatBtn = page.getByRole("button", { name: "Threat (1)" });
    await expect(threatBtn).toBeEnabled();

    const gutResponsePromise = page.waitForResponse(
      (res) =>
        res.url().includes(`/api/runs/${runId}/signals/`) &&
        res.url().endsWith("/gut") &&
        res.request().method() === "PUT",
    );
    await threatBtn.click();
    const gutRes = await gutResponsePromise;
    expect(gutRes.status()).toBe(200);

    const manualVerifyCheckbox = page.getByLabel(
      "I checked the diff myself and this change is real.",
    );
    if (await manualVerifyCheckbox.isVisible()) {
      await manualVerifyCheckbox.check();
    }

    if (idx === 0) {
      await page.getByRole("radio", { name: /Material threat/ }).click();
      await page.getByRole("radio", { name: "Counter-Position" }).click();
      await page
        .locator("#gate-rationale-input")
        .fill(
          `Signal ${idx + 1}: Tallyflow's flat €49 agency plan shields small teams from Checkwise per-seat creep.`,
        );
    } else {
      await page.getByRole("radio", { name: /Ignore \/ noise/ }).click();
      await page
        .locator("#gate-rationale-input")
        .fill(
          `Signal ${idx + 1}: Secondary detail outside Tallyflow's core agency buyer workflow for this scenario.`,
        );
    }

    const decisionResponsePromise = page.waitForResponse(
      (res) =>
        res.url().includes(`/api/runs/${runId}/signals/`) &&
        res.url().endsWith("/decision") &&
        res.request().method() === "PUT",
    );
    await page.getByRole("button", { name: "Save & next signal →" }).click();
    const decisionRes = await decisionResponsePromise;
    expect(decisionRes.status()).toBe(200);

    await expect(
      page.getByRole("heading", {
        name: `Signals (${idx + 1} of ${totalSignals} decided)`,
      }),
    ).toBeVisible();
  }

  const submitAllBtn = page.getByRole("button", { name: "Submit all decisions" });
  await expect(submitAllBtn).toBeEnabled();
  await submitAllBtn.click();

  const confirmBtn = page.getByRole("button", { name: "Confirm & generate" });
  await expect(confirmBtn).toBeVisible();
  await confirmBtn.click();

  await page.waitForURL(new RegExp(`/run/${runId}/outputs$`), {
    timeout: 60_000,
  });
  await expect(
    page.getByRole("heading", { name: "Outputs & Draft Review" }),
  ).toBeVisible();

  const draftCards = page.locator("article");
  // count() does not auto-wait; drafts render after the heading.
  await expect(draftCards.first()).toBeVisible();
  const draftCount = await draftCards.count();
  expect(draftCount).toBeGreaterThan(0);

  for (let i = 0; i < draftCount; i += 1) {
    const card = draftCards.nth(i);
    const pendingBadge = card.getByText("Pending review", { exact: true });
    if (await pendingBadge.isVisible()) {
      const reviewPromise = page.waitForResponse(
        (res) =>
          res.url().includes(`/api/runs/${runId}/drafts/`) &&
          res.request().method() === "PUT",
      );
      await card.getByRole("button", { name: "Accept" }).click();
      const reviewRes = await reviewPromise;
      expect(reviewRes.status()).toBe(200);
      await expect(card.getByText("Accepted", { exact: true })).toBeVisible();
    }
  }

  await expect(
    page.getByText("All drafts reviewed — run completed and ready for export."),
  ).toBeVisible();

  await page.getByRole("link", { name: "View Audit Log" }).click();
  await page.waitForURL(new RegExp(`/run/${runId}/audit$`));
  await expect(
    page.getByRole("heading", { name: "Decision Audit Log" }),
  ).toBeVisible();
  await expect(page.getByText(/Chain intact/)).toBeVisible();

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "rivaldiff-e2e-audit-"));
  try {
    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download .json" }).click();
    const download = await downloadPromise;
    const savedAuditPath = path.join(
      tmpDir,
      download.suggestedFilename() || `rivaldiff-${runId}-audit.json`,
    );
    await download.saveAs(savedAuditPath);

    const verifyResult = spawnSync(
      "python3",
      [VERIFY_AUDIT_SCRIPT, savedAuditPath],
      { encoding: "utf-8" },
    );
    expect(verifyResult.status, verifyResult.stderr).toBe(0);
    expect(verifyResult.stdout.trim()).toMatch(/^OK:/);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
