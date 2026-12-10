import { expect, type Page } from "@playwright/test";
import type { Camera, Mesh, Object3D, Scene, WebGLRenderer } from "three";

type ProbeWindow = Window & {
  __THREE_DEVTOOLS__?: EventTarget;
  measurePackage?: () => { fraction: number; calls: number };
  visibleMeshTypes?: () => string[] | undefined;
};

/** Test-only. Compare the same camera frame with and without the package.
 * A canvas, grid, bounding box or advancing PLC tick alone cannot pass. */
export async function installViewportProbe(page: Page) {
  await page.addInitScript(() => {
    const w = window as ProbeWindow;
    const hook = (w.__THREE_DEVTOOLS__ ??= new EventTarget());
    hook.addEventListener("observe", (event) => {
      const renderer = (event as CustomEvent).detail as WebGLRenderer & {
        isWebGLRenderer?: boolean;
      };
      if (!renderer?.isWebGLRenderer) return;
      const render = renderer.render.bind(renderer);
      let main: { scene: Scene; camera: Camera } | undefined;
      renderer.render = (scene, camera) => {
        render(scene, camera);
        if (
          scene.children.some((c) => c.type === "GridHelper") &&
          !renderer.getRenderTarget()
        )
          main = { scene: scene as Scene, camera };
      };
      w.visibleMeshTypes = () => {
        if (!main || renderer.getContext().isContextLost()) return;
        const types: string[] = [];
        main.scene.traverseVisible((object) => {
          const mesh = object as Mesh;
          if (mesh.isMesh) types.push(mesh.geometry.type);
        });
        return types;
      };
      w.measurePackage = () => {
        const gl = renderer.getContext();
        const none = { fraction: 0, calls: 0 };
        if (
          !main ||
          gl.isContextLost() ||
          !main.camera.matrixWorld.elements.every(Number.isFinite)
        )
          return none;
        let model: Object3D | null = null;
        main.scene.traverse((o) => {
          if (o.userData.sceneNodeIndex === 0) model = o.parent;
        });
        const root = model as Object3D | null;
        if (!root?.visible) return none;
        const width = Math.floor(gl.drawingBufferWidth * 0.78),
          height = Math.floor(gl.drawingBufferHeight * 0.75);
        if (!width || !height) return none;
        const pixels = () => {
          const data = new Uint8Array(width * height * 4);
          gl.readPixels(
            (gl.drawingBufferWidth - width) >> 1,
            (gl.drawingBufferHeight - height) >> 1,
            width,
            height,
            gl.RGBA,
            gl.UNSIGNED_BYTE,
            data,
          );
          return data;
        };
        render(main.scene, main.camera);
        const foreground = pixels(),
          calls = renderer.info.render.calls;
        try {
          root.visible = false;
          render(main.scene, main.camera);
          const background = pixels();
          let changed = 0,
            samples = 0;
          for (let i = 0; i < foreground.length; i += 32) {
            samples++;
            if (
              [0, 1, 2].some(
                (channel) =>
                  Math.abs(foreground[i + channel] - background[i + channel]) >
                  10,
              )
            )
              changed++;
          }
          return { fraction: changed / samples, calls };
        } finally {
          root.visible = true;
          render(main.scene, main.camera);
        }
      };
    });
  });
}

export async function expectOnlyFloor(page: Page) {
  await expect
    .poll(() =>
      page.evaluate(() => (window as ProbeWindow).visibleMeshTypes?.()),
    )
    .toEqual(["PlaneGeometry"]);
}

export async function expectVisiblePackage(page: Page) {
  await expect
    .poll(
      () =>
        page.evaluate(() => {
          const frame = (window as ProbeWindow).measurePackage?.();
          return (
            !!frame &&
            frame.fraction > 0.01 &&
            frame.calls > 0 &&
            frame.calls < 1200
          );
        }),
      {
        timeout: 30000,
        message:
          "The scene must contribute visible model pixels within the draw-call budget",
      },
    )
    .toBe(true);
}
