import { render } from "solid-js/web";
import { App } from "./App";
import "./styles.css";
import "./layout.css";
import { startAutoTitles } from "./lib/autotitle";

render(() => <App />, document.getElementById("root")!);
startAutoTitles();
