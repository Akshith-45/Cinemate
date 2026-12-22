import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import CompactAttachment from "./components/chat/CompactAttachment";
import ConversationView from "./components/chat/ConversationView";
import {
  fetchGiphyGifById,
  fetchGiphyGifsByIds,
  fetchTrendingGiphyGifs,
  searchGiphyGifs,
} from "./api/giphyApi";

describe("GIPHY-only direct client migration, batching & legacy compatibility", () => {
  beforeEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("handles missing VITE_GIPHY_API_KEY gracefully without network calls", async () => {
    vi.stubEnv("VITE_GIPHY_API_KEY", "");
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);

    const searchRes = await searchGiphyGifs({ query: "cinema" });
    const trendRes = await fetchTrendingGiphyGifs();
    const batchRes = await fetchGiphyGifsByIds(["g1", "g2"]);

    expect(searchRes.configured).toBe(false);
    expect(searchRes.items).toEqual([]);
    expect(trendRes.configured).toBe(false);
    expect(batchRes.configured).toBe(false);
    expect(batchRes.itemsById).toEqual({});
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("calls GIPHY directly with cache: no-store, rating=pg-13, and handles 429/401 errors", async () => {
    vi.stubEnv("VITE_GIPHY_API_KEY", "test-public-giphy-key");

    const fetchMock = vi.fn().mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({
        data: [
          {
            id: "g1",
            title: "First",
            images: {
              fixed_height_small: { url: "https://media.giphy.com/media/g1/100.gif" },
              fixed_height: { url: "https://media.giphy.com/media/g1/200.gif", width: "200", height: "150" },
            },
          },
        ],
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await searchGiphyGifs({ query: "cinema", limit: 10 });
    expect(res.configured).toBe(true);
    expect(res.items[0].preview_url).toBe("https://media.giphy.com/media/g1/100.gif");
    expect(res.items[0].url).toBe("https://media.giphy.com/media/g1/200.gif");

    const [calledUrl, calledOpts] = fetchMock.mock.calls[0];
    expect(calledUrl).toContain("https://api.giphy.com/v1/gifs/search");
    expect(calledUrl).toContain("rating=pg-13");
    expect(calledOpts.cache).toBe("no-store");

    fetchMock.mockResolvedValueOnce({ ok: false, status: 429 });
    await expect(searchGiphyGifs({ query: "cinema" })).rejects.toThrow(/rate limit/i);

    fetchMock.mockResolvedValueOnce({ ok: false, status: 401 });
    await expect(fetchTrendingGiphyGifs()).rejects.toThrow(/invalid or unauthorized/i);
  });

  it("batches >50 GIPHY IDs, deduplicates repeated IDs, and handles failed batches gracefully", async () => {
    vi.stubEnv("VITE_GIPHY_API_KEY", "test-public-giphy-key");

    const ids = Array.from({ length: 55 }, (_, idx) => `g-${idx}`);
    // Include duplicates
    const withDupes = [...ids, "g-0", "g-1", "g-54"];

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({
          data: ids.slice(0, 50).map((id) => ({
            id,
            title: id,
            images: { fixed_height: { url: `https://media.giphy.com/media/${id}/200.gif` } },
          })),
        }),
      })
      .mockResolvedValueOnce({ ok: false, status: 500 });

    vi.stubGlobal("fetch", fetchMock);

    const res = await fetchGiphyGifsByIds(withDupes);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    const [url1, opts1] = fetchMock.mock.calls[0];
    const [url2] = fetchMock.mock.calls[1];
    expect(url1).toContain("https://api.giphy.com/v1/gifs?");
    expect(opts1.cache).toBe("no-store");

    const parsed1 = new URL(url1).searchParams.get("ids").split(",");
    const parsed2 = new URL(url2).searchParams.get("ids").split(",");
    expect(parsed1).toHaveLength(50);
    expect(parsed2).toHaveLength(5);

    expect(Object.keys(res.itemsById)).toHaveLength(50);
    expect(res.failedIds).toEqual(["g-50", "g-51", "g-52", "g-53", "g-54"]);
  });

  it("batches conversation history GIFs into 1 request, re-fetches on reload without caching, and renders legacy Tenor", async () => {
    vi.stubEnv("VITE_GIPHY_API_KEY", "test-public-giphy-key");

    const fetchMock = vi.fn().mockImplementation(async (url) => {
      if (String(url).includes("https://api.giphy.com/v1/gifs?")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            data: [
              {
                id: "g-a",
                title: "GIF A",
                images: { fixed_height: { url: "https://media.giphy.com/media/g-a/200.gif", width: "200", height: "120" } },
              },
              {
                id: "g-b",
                title: "GIF B",
                images: { fixed_height: { url: "https://media.giphy.com/media/g-b/200.gif", width: "200", height: "120" } },
              },
            ],
          }),
        };
      }
      return { ok: false, status: 404 };
    });
    vi.stubGlobal("fetch", fetchMock);

    const conv = {
      id: "conv-batch",
      conversation_type: "group",
      group_name: "Batch Room",
      participants: [{ id: "u1", username: "alex" }],
    };
    const msgs = [
      {
        id: "m1",
        sender_id: "u1",
        content: "One",
        attachments: [{ type: "gif", provider: "giphy", provider_id: "g-a", title: "GIF A" }],
        reactions: {},
        created_at: new Date().toISOString(),
      },
      {
        id: "m2",
        sender_id: "u1",
        content: "Duplicate A",
        attachments: [{ type: "gif", provider: "giphy", provider_id: "g-a", title: "GIF A" }],
        reactions: {},
        created_at: new Date().toISOString(),
      },
      {
        id: "m3",
        sender_id: "u1",
        content: "Two",
        attachments: [{ type: "gif", provider: "giphy", provider_id: "g-b", title: "GIF B" }],
        reactions: {},
        created_at: new Date().toISOString(),
      },
      {
        id: "m4",
        sender_id: "u1",
        content: "Legacy",
        attachments: [
          {
            type: "gif",
            provider: "tenor",
            provider_id: "old-t1",
            url: "https://media.tenor.com/old/t1.gif",
            title: "Legacy Tenor",
          },
        ],
        reactions: {},
        created_at: new Date().toISOString(),
      },
    ];

    const { unmount } = render(
      <MemoryRouter>
        <ConversationView conversation={conv} messages={msgs} currentUserId="u1" />
      </MemoryRouter>
    );

    expect((await screen.findAllByAltText("GIF A"))).toHaveLength(2);
    expect(await screen.findByAltText("GIF B")).toBeTruthy();
    expect(screen.getByAltText("Legacy Tenor").getAttribute("src")).toBe("https://media.tenor.com/old/t1.gif");
    expect(screen.getByText("TENOR")).toBeTruthy();

    // Only ONE batched GIPHY request for g-a,g-b (even with 3 GIPHY messages & duplicate g-a)
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(new URL(fetchMock.mock.calls[0][0]).searchParams.get("ids")).toBe("g-a,g-b");

    // Conversation reload (unmount + remount) re-fetches directly without caching
    unmount();
    render(
      <MemoryRouter>
        <ConversationView conversation={conv} messages={msgs} currentUserId="u1" />
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
  });

  it("supports standalone CompactAttachment and fetchGiphyGifById", async () => {
    vi.stubEnv("VITE_GIPHY_API_KEY", "test-public-giphy-key");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({
          data: {
            id: "g99",
            title: "Single GIF",
            images: { fixed_height: { url: "https://media.giphy.com/media/g99/200.gif" } },
          },
        }),
      })
    );

    const item = await fetchGiphyGifById("g99");
    expect(item?.url).toBe("https://media.giphy.com/media/g99/200.gif");

    render(
      <MemoryRouter>
        <CompactAttachment attachment={{ type: "gif", provider: "giphy", provider_id: "g99", title: "Single GIF" }} />
      </MemoryRouter>
    );
    expect(await screen.findByAltText("Single GIF")).toBeTruthy();
    expect(screen.getByText("Powered by GIPHY")).toBeTruthy();
  });
});
