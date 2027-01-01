import { expect, test } from "@playwright/test";
import { apiClient, signIn } from "@amy-workspaice/suite/testing";

const fakeAi = process.env.AMY_FAKE_AI_URL ?? "";
const call = apiClient(process.env.AMY_URL ?? "http://127.0.0.1:8520");

type Asked = { path: string; body: { messages?: { content: string }[] } };

async function asked(path: string): Promise<Asked[]> {
  const r = await fetch(`${fakeAi}/fake/requests`);
  return ((await r.json()) as Asked[]).filter((x) => x.path === path);
}

test.beforeEach(async ({}, info) => {
  test.skip(info.project.name !== "desktop", "once is enough");
  test.skip(!fakeAi, "needs the fake AI (e2e.yml fake-ai: true)");
});

test("Draft with AI makes a whole presentation from a description", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: /Draft with AI/ }).click();
  const dialog = page.getByRole("dialog", { name: "Draft a presentation" });
  await dialog.locator("textarea").fill("A short talk for the garden club about what to plant this spring");
  await dialog.getByRole("button", { name: /Draft it/ }).click();
  await expect(dialog).toContainText("Garden club plans", { timeout: 15_000 });
  await expect(dialog).toContainText("3 slides");
  await dialog.getByRole("button", { name: /Create presentation/ }).click();
  await expect(page).toHaveURL(/\/d\//);
  await expect(page.getByText("What we grow").first()).toBeVisible();
  const prompts = await asked("/v1/chat/completions");
  expect(prompts.some((p) => (p.body.messages ?? []).some((m) => m.content.includes("garden club")))).toBe(true);
});

test("Write notes for this slide suggests speaker notes to accept", async ({ page }) => {
  const list = (await call("GET", "/api/decks")) as { id: string; title: string }[];
  const deck = list.find((d) => d.title.startsWith("Quarterly update"));
  if (!deck) throw new Error("the seed's deck is missing");
  await signIn(page);
  await page.goto(`/d/${deck.id}`);
  await page.locator("summary", { hasText: "AI" }).click();
  await page.getByRole("button", { name: "Write notes for this slide" }).click();
  const dialog = page.getByRole("dialog", { name: "AI suggestion" });
  await expect(dialog).toContainText("thank the sales team", { timeout: 15_000 });
  await dialog.getByRole("button", { name: /Accept/ }).click();
  await expect(page.getByPlaceholder("What to say on this slide (only you see these)")).toHaveValue(/thank the sales team/);
});
