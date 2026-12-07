import contract from "./contract.json";
import { createTransportDriver } from "./behavior";
import { FloorNavigation } from "./planRoute";
const agvModule = {
  type: "agv" as const,
  contract,
  createTransportDriver,
  createNavigation: (map: ConstructorParameters<typeof FloorNavigation>[0]) =>
    new FloorNavigation(map),
};
export default agvModule;
