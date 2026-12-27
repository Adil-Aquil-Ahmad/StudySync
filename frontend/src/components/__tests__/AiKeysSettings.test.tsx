import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import AiKeysSettings from "../AiKeysSettings";

afterEach(() => {
  delete window.desktopKeys;
});

describe("AiKeysSettings", () => {
  it("is hidden in a plain browser, where keys live on the server", () => {
    const { container } = render(<AiKeysSettings />);
    expect(container).toBeEmptyDOMElement();
  });

  it("adds, removes and saves keys with the parent PIN, never seeing full keys", async () => {
    const save = vi.fn().mockResolvedValue({ ok: true, message: "Saved 2 Gemini and 0 Groq keys. Restarting…" });
    window.desktopKeys = {
      list: vi.fn().mockResolvedValue({
        gemini: [{ id: 0, masked: "AIza…9Qk2" }],
        groq: [{ id: 0, masked: "gsk_…abcd" }],
        build: "lite",
      }),
      check: vi.fn().mockResolvedValue({ ok: true, message: "Key works." }),
      save,
    };
    render(<AiKeysSettings />);
    expect(await screen.findByText("AIza…9Qk2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Add a Google Gemini key" }));
    fireEvent.change(screen.getByPlaceholderText("Paste a Gemini API key"), { target: { value: "AIzaNEWKEY12345" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText("✓ Key works.")).toBeInTheDocument();

    // Remove the Groq key (the last "Remove" button belongs to the Groq list).
    const removes = screen.getAllByRole("button", { name: "Remove this key" });
    fireEvent.click(removes[removes.length - 1]);

    const saveButton = screen.getByRole("button", { name: /save keys/i });
    expect(saveButton).toBeDisabled();
    fireEvent.change(screen.getByPlaceholderText("Parent PIN"), { target: { value: "1234" } });
    fireEvent.click(saveButton);

    await waitFor(() =>
      expect(save).toHaveBeenCalledWith({ pin: "1234", gemini: [{ keep: 0 }, { key: "AIzaNEWKEY12345" }], groq: [], youtube: [] }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent("Restarting");
  });
});
