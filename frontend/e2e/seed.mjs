import { apiClient, waitHealthy } from "@amy-workspaice/suite/testing";

const url = process.env.AMY_URL ?? "http://127.0.0.1:8520";
const call = apiClient(url);
await waitHealthy(url);

await call("POST", "/api/decks", {
  title: "Quarterly update for the whole team, with a long title",
  deck: {
    theme: "dark",
    slides: [
      { layout: "title", title: "Q3 update", subtitle: "Where we stand" },
      { layout: "bullets", title: "Highlights", body: "- Revenue up 18%\n- Two new customers\n- Hiring is behind plan" },
      { layout: "stat", title: "18%", subtitle: "revenue growth since Q2" },
    ],
  },
});
await call("POST", "/api/decks", { title: "Empty deck" });
console.log("seeded");
