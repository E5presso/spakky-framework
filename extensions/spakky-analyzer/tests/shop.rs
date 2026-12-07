//! Runs the analyzer on a small invented project written to a temporary directory.

use std::fs;
use std::path::PathBuf;

use spakky_analyzer::events::{EventFlow, NodeKind};
use spakky_analyzer::pods::{DependencyState, PodGraph};
use spakky_analyzer::source::load;
use spakky_analyzer::symbols::SymbolTable;

const CONTRACTS: &str = r#"
from abc import ABC, abstractmethod

from spakky.domain.models.event import AbstractIntegrationEvent


class OrderPlaced(AbstractIntegrationEvent):
    order_id: str


class StockReserved(AbstractIntegrationEvent):
    order_id: str


class INotifier(ABC):
    @abstractmethod
    def notify(self, text: str) -> None: ...
"#;

const SHOP: &str = r#"
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.annotations.primary import Primary
from spakky.core.stereotype.usecase import UseCase
from spakky.event.event_publisher import IEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event

from contracts import INotifier, OrderPlaced, StockReserved


@Pod()
class MailNotifier(INotifier):
    def notify(self, text: str) -> None: ...


@Primary()
@Pod()
class PushNotifier(INotifier):
    def notify(self, text: str) -> None: ...


@UseCase()
class PlaceOrderUseCase:
    def __init__(self, bus: IEventBus, notifier: INotifier) -> None:
        self._bus = bus
        self._notifier = notifier

    def run(self, order_id: str) -> None:
        self._bus.send(OrderPlaced(order_id=order_id))


@EventHandler()
class StockHandler:
    def __init__(self, bus: IEventBus, notifiers: list[INotifier]) -> None:
        self._bus = bus
        self._notifiers = notifiers

    @on_event(OrderPlaced)
    def reserve(self, event: OrderPlaced) -> None:
        self._bus.send(StockReserved(order_id=event.order_id))

    @on_event(StockReserved)
    def reopen(self, event: StockReserved) -> None:
        self._bus.send(OrderPlaced(order_id=event.order_id))
"#;

fn project(name: &str) -> PathBuf {
    let root = std::env::temp_dir().join(format!("spakky-analyzer-{name}-{}", std::process::id()));
    fs::create_dir_all(&root).expect("create the project directory");
    fs::write(root.join("contracts.py"), CONTRACTS).expect("write contracts.py");
    fs::write(root.join("shop.py"), SHOP).expect("write shop.py");
    root
}

#[test]
fn pod_parameters_receive_the_pod_the_container_would_choose() {
    let root = project("pods");
    let modules = load(&root, None).expect("load the project");
    let graph = PodGraph::analyze(&SymbolTable::new(&modules));
    fs::remove_dir_all(&root).expect("remove the project directory");

    let use_case = graph
        .pods
        .iter()
        .find(|pod| pod.name == "PlaceOrderUseCase")
        .expect("use case");
    let notifier = &use_case.dependencies[1];
    assert_eq!(notifier.state, DependencyState::Resolved);
    assert_eq!(graph.pods[notifier.chosen[0]].name, "PushNotifier");
    assert_eq!(use_case.dependencies[0].state, DependencyState::External);

    let handler = graph
        .pods
        .iter()
        .find(|pod| pod.name == "StockHandler")
        .expect("handler");
    assert_eq!(handler.dependencies[1].state, DependencyState::Collection);
    assert_eq!(handler.dependencies[1].chosen.len(), 2);
    assert!(graph.findings().is_empty());
}

#[test]
fn event_flow_lists_handlers_emissions_and_the_loop_between_them() {
    let root = project("events");
    let modules = load(&root, None).expect("load the project");
    let flow = EventFlow::analyze(&SymbolTable::new(&modules));
    fs::remove_dir_all(&root).expect("remove the project directory");

    let names: Vec<&str> = flow.nodes.iter().map(|node| node.name.as_str()).collect();
    assert_eq!(names, ["StockHandler.reopen", "StockHandler.reserve"]);
    let reserve = &flow.nodes[1];
    assert_eq!(reserve.kind, NodeKind::OnEvent);
    assert_eq!(reserve.event.as_deref(), Some("OrderPlaced"));
    assert_eq!(reserve.emits(), ["StockReserved"]);
    assert_eq!(reserve.emissions[0].source, "shop.py:40");

    assert_eq!(flow.cycles().len(), 1);
    let cycle = flow
        .issues
        .iter()
        .find(|issue| issue.kind == "event_cycle")
        .expect("cycle issue");
    assert_eq!(
        cycle.subject,
        "StockReserved -> OrderPlaced -> StockReserved"
    );
}
