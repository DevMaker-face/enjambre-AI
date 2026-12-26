import { describe, expect, it } from "vitest";
import { parsearConfigQr } from "./qr";

describe("parsearConfigQr", () => {
  it("lee url, token y nombre de un enlace mur://config", () => {
    const qr =
      "mur://config?url=http%3A%2F%2F192.168.1.40%3A8101&token=xG7sH6jR18TvMePFBX-2wUHebp0udTncvh21gyY1djU&name=MUR-7FE2A1";
    expect(parsearConfigQr(qr)).toEqual({
      url: "http://192.168.1.40:8101",
      token: "xG7sH6jR18TvMePFBX-2wUHebp0udTncvh21gyY1djU",
      nombre: "MUR-7FE2A1",
    });
  });

  it("acepta url con barra final y sin parámetro name", () => {
    const qr = "mur://config?url=http://10.0.0.5:8101/&token=abcdefgh12345678";
    expect(parsearConfigQr(qr)).toEqual({
      url: "http://10.0.0.5:8101",
      token: "abcdefgh12345678",
      nombre: "",
    });
  });

  it("rechaza textos que no son un enlace mur://config", () => {
    expect(parsearConfigQr("https://example.com")).toBeNull();
    expect(parsearConfigQr("hola mundo")).toBeNull();
    expect(parsearConfigQr("")).toBeNull();
  });

  it("rechaza enlaces sin token o con url no http(s)", () => {
    expect(parsearConfigQr("mur://config?url=http://192.168.1.40:8101")).toBeNull();
    expect(parsearConfigQr("mur://config?url=http://192.168.1.40:8101&token=corto")).toBeNull();
    expect(
      parsearConfigQr("mur://config?url=javascript:alert(1)&token=abcdefgh12345678")
    ).toBeNull();
  });

  it("rechaza otros esquemas aunque tengan los mismos parámetros", () => {
    const qr =
      "otro://config?url=http%3A%2F%2F192.168.1.40%3A8101&token=xG7sH6jR18TvMePFBX-2wUHebp0udTncvh21gyY1djU";
    expect(parsearConfigQr(qr)).toBeNull();
  });
});
