import { expect, it } from "vitest";
import { highlightStyle } from "./geometry";

it("places a highlight proportionally, so it holds at any rendered width", () => {
  expect(highlightStyle([100, 200, 300, 220], 400, 800)).toEqual({
    left: "25%",
    top: "25%",
    width: "50%",
    height: "2.5%",
  });
});
