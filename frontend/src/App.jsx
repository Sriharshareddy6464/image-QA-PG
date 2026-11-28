import ChatStudio from "./pages/ChatStudio";
import Workflow from "./pages/Workflow";
import { ROUTES, useRoute } from "./router";

export default function App() {
  const path = useRoute();
  return path === ROUTES.studio ? <ChatStudio /> : <Workflow />;
}
