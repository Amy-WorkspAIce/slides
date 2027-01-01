import { expect, test } from "@playwright/test";
import { apiClient, screenTests, type Screen } from "@amy-workspaice/suite/testing";

const call = apiClient(process.env.AMY_URL ?? "http://127.0.0.1:8520");

const SCREENS: Screen[] = [
  { name: "decks", path: "/" },
  { name: "trash", path: "/trash" },
  { name: "settings", path: "/settings" },
];

screenTests(test, expect, SCREENS);

test("a deck opens cleanly and fits the screen", async ({ page }, info) => {
  const list = (await call("GET", "/api/decks")) as { id: string; title: string }[];
  const deck = list.find((d) => d.title.startsWith("Quarterly update"));
  if (!deck) throw new Error("the seed's deck is missing");
  await page.goto("/#amy-key=test-key");
  await page.goto(`/d/${deck.id}`);
  await expect(page.getByText("Q3 update").first()).toBeVisible();
  await page.screenshot({ path: `e2e/screens/${info.project.name}/deck.png`, fullPage: true });
});
