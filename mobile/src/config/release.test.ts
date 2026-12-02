// Compilación de producción: solo HTTPS y llave de firma propia (plugins/release.js).
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { releaseProblems, applySigning } = require("../../plugins/release");

const SIGNING = {
  FF_UPLOAD_STORE_FILE: "/llaves/ficticia.jks",
  FF_UPLOAD_STORE_PASSWORD: "x",
  FF_UPLOAD_KEY_ALIAS: "fleetflow",
  FF_UPLOAD_KEY_PASSWORD: "x",
};

describe("compilación de producción", () => {
  it("no exige nada en desarrollo", () => {
    expect(releaseProblems({ FF_API_BASE_URL: "http://127.0.0.1:8010/api/v1", FF_ALLOW_CLEARTEXT: "1" })).toEqual([]);
  });

  it("acepta HTTPS con llave propia", () => {
    expect(releaseProblems({ FF_PRODUCCION: "1", FF_API_BASE_URL: "https://app.ejemplo-fleetflow.co/api/v1", ...SIGNING })).toEqual([]);
  });

  it.each([
    ["http://app.ejemplo-fleetflow.co/api/v1", "https://"],
    ["https://127.0.0.1:8010/api/v1", "local"],
    ["https://192.168.1.20/api/v1", "local"],
    ["", "https://"],
  ])("rechaza la URL %s", (url, msg) => {
    const p = releaseProblems({ FF_PRODUCCION: "1", FF_API_BASE_URL: url, ...SIGNING });
    expect(p.join(" ")).toContain(msg);
  });

  it("rechaza tráfico sin cifrar y la falta de llave", () => {
    const p = releaseProblems({ FF_PRODUCCION: "1", FF_API_BASE_URL: "https://app.ejemplo-fleetflow.co/api/v1", FF_ALLOW_CLEARTEXT: "1" });
    expect(p).toContain("FF_ALLOW_CLEARTEXT no se permite en producción");
    expect(p).toContain("Falta FF_UPLOAD_STORE_FILE (llave de firma)");
  });

  it("firma solo el tipo release con la llave propia", () => {
    const gradle = [
      "    signingConfigs {",
      "        debug {",
      "            storeFile file('debug.keystore')",
      "        }",
      "    }",
      "    buildTypes {",
      "        debug {",
      "            signingConfig signingConfigs.debug",
      "        }",
      "        release {",
      "            // Caution!",
      "            signingConfig signingConfigs.debug",
      "            minifyEnabled false",
      "        }",
      "    }",
    ].join("\n");
    const out: string = applySigning(gradle);
    expect(out).toContain('storeFile file(System.getenv("FF_UPLOAD_STORE_FILE"))');
    expect(out.match(/signingConfig signingConfigs\.debug/g)).toHaveLength(1);
    expect(out).toContain('signingConfig(System.getenv("FF_UPLOAD_STORE_FILE") ? signingConfigs.release : signingConfigs.debug)');
    expect(applySigning(out)).toBe(out);
  });
});
