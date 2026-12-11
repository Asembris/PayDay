import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

// jsdom has no WebGL. Stages detect this and fall back to their accessible HTML layer.
HTMLCanvasElement.prototype.getContext = vi.fn(() => null) as unknown as HTMLCanvasElement["getContext"];
window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
