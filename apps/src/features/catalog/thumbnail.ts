import {
  Box3,
  Vector3,
  WebGLRenderer,
  Scene,
  PerspectiveCamera,
  HemisphereLight,
  DirectionalLight,
} from "three";
import type { CatalogEntry } from "@/contracts/catalog";
import { fetchPublicModel } from "@/services/PublicModelCatalog";
import { acquireModel } from "@/services/ModelRepository";

let renderer: WebGLRenderer | undefined;
let queue = Promise.resolve();
const cache = new Map<string, string>();
async function render(entry: CatalogEntry, live: () => boolean) {
  const cached = cache.get(entry.modelSha256);
  if (cached || !live()) return cached;
  if (!renderer) {
    renderer = new WebGLRenderer({ alpha: true, antialias: true });
    renderer.setSize(128, 128);
  }
  const loaded = await acquireModel("sha256-" + entry.modelSha256, () =>
    fetchPublicModel(entry),
  );
  try {
    const scene = new Scene();
    const camera = new PerspectiveCamera(30, 1, 0.001, 5000);
    const bounds = new Box3().setFromObject(loaded.root);
    if (bounds.isEmpty()) return;
    const center = bounds.getCenter(new Vector3());
    const span = bounds.getSize(new Vector3()).length();
    const key = new DirectionalLight(0xffffff, 2.5);
    key.position.set(1, 3, 2);
    scene.add(loaded.root, new HemisphereLight(0xffffff, 0xaec4db, 2.1), key);
    camera.position
      .copy(center)
      .addScaledVector(new Vector3(1, 0.85, 1.45).normalize(), span * 1.95);
    camera.lookAt(center);
    renderer.render(scene, camera);
    const png = renderer.domElement.toDataURL();
    cache.set(entry.modelSha256, png);
    return png;
  } finally {
    loaded.release();
  }
}
export function thumbnail(entry: CatalogEntry, live: () => boolean) {
  const request = queue.then(() => render(entry, live));
  queue = request.then(
    () => {},
    () => {},
  );
  return request;
}
