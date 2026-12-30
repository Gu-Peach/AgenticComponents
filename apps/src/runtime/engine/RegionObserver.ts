/** 将物料位置换算到输送带的局部坐标，结合支承状态判断入口是否空闲、物料是否到达出口或掉落。 */

import type { CompiledRuntimeScene } from "@/contracts/runtime";
import type { BodyPose } from "@/contracts/physics";
export function observeRegions(
  scene: CompiledRuntimeScene,
  pose: BodyPose,
  support: boolean,
) {
  const dx = pose.position[0] - scene.origin[0],
    dz = pose.position[2] - scene.origin[2],
    x = Math.cos(scene.yaw) * dx - Math.sin(scene.yaw) * dz;
  const z = Math.sin(scene.yaw) * dx + Math.cos(scene.yaw) * dz;
  const atExit =
    support &&
    x >= scene.exit[0] &&
    x <= scene.exit[1] &&
    Math.abs(z) < scene.physics.surfaceSize[2] / 2;
  const y = pose.position[1] - scene.origin[1];
  return {
    entryClear: !(
      x >= scene.entry[0] &&
      x <= scene.entry[1] &&
      Math.abs(z) < scene.physics.surfaceSize[2] / 2 &&
      y >= scene.regionHeight[0] &&
      y <= scene.regionHeight[1]
    ),
    atExit,
    // A short roller deck may itself be below the legacy 20 cm threshold.
    fallen: !support && y < Math.min(0.2, scene.regionHeight[0]),
  };
}
