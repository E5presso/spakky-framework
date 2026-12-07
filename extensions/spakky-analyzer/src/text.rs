//! The words an editor shows, in the language of the editor.

/// Language of the lenses, hints, hovers and diagnostics.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Language {
    #[default]
    English,
    Korean,
}

const KOREAN_LOCALE: &str = "ko";

fn counted(count: usize, one: &str) -> String {
    if count == 1 {
        format!("{count} {one}")
    } else {
        format!("{count} {one}s")
    }
}

impl Language {
    /// Return the language for an LSP locale such as `ko` or `ko-KR`; English for any other.
    pub fn of(locale: &str) -> Self {
        let primary = locale.split(['-', '_']).next().unwrap_or_default();
        if primary.eq_ignore_ascii_case(KOREAN_LOCALE) {
            Self::Korean
        } else {
            Self::English
        }
    }

    // Diagnostics of the pods.

    pub fn ambiguous_injection(self, count: usize, requested: &str, names: &str) -> String {
        match self {
            Self::English => format!(
                "{count} pods provide {requested} ({names}). Mark one with @Primary, or select one with a Qualifier."
            ),
            Self::Korean => format!(
                "{requested} 타입을 제공하는 Pod가 {count}개입니다({names}). 하나에 @Primary를 붙이거나 Qualifier로 고르세요."
            ),
        }
    }

    pub fn candidate(self, name: &str) -> String {
        match self {
            Self::English => format!("Candidate: {name}"),
            Self::Korean => format!("후보: {name}"),
        }
    }

    pub fn missing_pod(self, requested: &str) -> String {
        match self {
            Self::English => format!("No pod in this workspace provides {requested}."),
            Self::Korean => {
                format!("이 워크스페이스에 {requested} 타입을 제공하는 Pod가 없습니다.")
            }
        }
    }

    pub fn pod_cycle(self, chain: &str) -> String {
        match self {
            Self::English => format!("Pod dependency cycle: {chain}."),
            Self::Korean => format!("Pod 순환 의존: {chain}."),
        }
    }

    pub fn injected_here(self, injected: &str, into: &str) -> String {
        match self {
            Self::English => format!("{injected} is injected into {into} here"),
            Self::Korean => format!("여기서 {into}의 생성자가 {injected} Pod를 받습니다"),
        }
    }

    // Lenses and hints of the pods.

    pub fn injected_into(self, count: usize) -> String {
        match self {
            Self::English => format!("pod: injected into {}", counted(count, "place")),
            Self::Korean => format!("pod: {count}곳에 주입"),
        }
    }

    pub fn all_pods_of(self, count: usize, requested: &str) -> String {
        match self {
            Self::English => format!("all {count} pods of {requested}"),
            Self::Korean => format!("{requested} Pod {count}개 전부"),
        }
    }

    pub fn chosen_by_qualifier(self, count: usize) -> String {
        match self {
            Self::English => format!("one of {count} pods, chosen by its Qualifier"),
            Self::Korean => format!("Pod {count}개 중 Qualifier가 고르는 하나"),
        }
    }

    pub fn none_chosen(self, count: usize) -> String {
        match self {
            Self::English => format!("{count} pods, none chosen"),
            Self::Korean => format!("후보 {count}개, 고를 수 없음"),
        }
    }

    pub fn no_pod(self) -> String {
        match self {
            Self::English => "no pod".to_owned(),
            Self::Korean => "Pod 없음".to_owned(),
        }
    }

    pub fn provided_outside(self, requested: &str) -> String {
        match self {
            Self::English => format!("{requested}, provided outside this workspace"),
            Self::Korean => format!("{requested}, 워크스페이스 밖에서 제공"),
        }
    }

    // Hover on a constructor parameter. `requested` and `chosen` are already Markdown.

    pub fn injects_only_candidate(self, chosen: &str, requested: &str) -> String {
        match self {
            Self::English => {
                format!("Injects {chosen}: it is the only pod that provides {requested}.")
            }
            Self::Korean => {
                format!("{chosen} 주입: {requested} 타입을 제공하는 Pod가 이것 하나입니다.")
            }
        }
    }

    pub fn injects_primary(self, chosen: &str, requested: &str, count: usize) -> String {
        match self {
            Self::English => format!(
                "Injects {chosen}: it is the only `@Primary` among the {count} pods that provide {requested}."
            ),
            Self::Korean => format!(
                "{chosen} 주입: {requested} 타입을 제공하는 Pod {count}개 중 `@Primary`가 붙은 것이 이것 하나입니다."
            ),
        }
    }

    pub fn injects_by_name(
        self,
        chosen: &str,
        requested: &str,
        count: usize,
        parameter: &str,
    ) -> String {
        match self {
            Self::English => format!(
                "Injects {chosen}: its pod name equals the parameter name `{parameter}`, among the {count} pods that provide {requested}."
            ),
            Self::Korean => format!(
                "{chosen} 주입: {requested} 타입을 제공하는 Pod {count}개 중 Pod 이름이 인자 이름 `{parameter}`과 같은 것입니다."
            ),
        }
    }

    pub fn injects(self, chosen: &str) -> String {
        match self {
            Self::English => format!("Injects {chosen}: "),
            Self::Korean => format!("{chosen} 주입"),
        }
    }

    pub fn injects_by_application(self, requested: &str) -> String {
        match self {
            Self::English => format!(
                "Each application injects its own pod of {requested}: the candidates below are in different applications."
            ),
            Self::Korean => format!(
                "애플리케이션마다 자기 {requested} Pod를 주입합니다. 아래 후보는 서로 다른 애플리케이션에 있습니다."
            ),
        }
    }

    pub fn one_per_application(self, count: usize) -> String {
        match self {
            Self::English => format!("one of {count} pods, by application"),
            Self::Korean => format!("애플리케이션마다 다른 Pod ({count}개)"),
        }
    }

    pub fn injects_collection(self, requested: &str, count: usize) -> String {
        match self {
            Self::English => {
                format!("Injects all {count} pods that provide {requested}, as a collection.")
            }
            Self::Korean => {
                format!("{requested} 타입을 제공하는 Pod {count}개를 모두 컬렉션으로 주입합니다.")
            }
        }
    }

    pub fn qualifier_chooses(self, requested: &str, count: usize) -> String {
        match self {
            Self::English => format!(
                "Its `Qualifier` chooses one of the {count} pods that provide {requested} when the application starts."
            ),
            Self::Korean => format!(
                "애플리케이션이 시작할 때 `Qualifier`가 {requested} 타입을 제공하는 Pod {count}개 중 하나를 고릅니다."
            ),
        }
    }

    pub fn ambiguous_explained(self, requested: &str, count: usize) -> String {
        match self {
            Self::English => format!(
                "Ambiguous: {count} pods provide {requested} and the container cannot choose one. It takes the only `@Primary`, or else the pod whose name equals the parameter name."
            ),
            Self::Korean => format!(
                "모호함: {requested} 타입을 제공하는 Pod가 {count}개인데 컨테이너가 하나를 고를 수 없습니다. 컨테이너는 `@Primary`가 하나뿐이면 그것을, 아니면 Pod 이름이 인자 이름과 같은 것을 고릅니다."
            ),
        }
    }

    pub fn missing_explained(self, requested: &str) -> String {
        match self {
            Self::English => format!("Missing: no pod in this workspace provides {requested}."),
            Self::Korean => {
                format!("없음: 이 워크스페이스에 {requested} 타입을 제공하는 Pod가 없습니다.")
            }
        }
    }

    pub fn external_explained(self, requested: &str) -> String {
        match self {
            Self::English => format!("{requested} is provided outside this workspace."),
            Self::Korean => format!("{requested} 타입은 이 워크스페이스 밖에서 제공합니다."),
        }
    }

    pub fn candidates(self) -> &'static str {
        match self {
            Self::English => "Candidates:",
            Self::Korean => "후보:",
        }
    }

    // Hover on a pod.

    pub fn pod_heading(self, name: &str, stereotype: &str, primary: bool) -> String {
        let primary = if primary { ", primary" } else { "" };
        match self {
            Self::English => format!("**{name}**: `{stereotype}` pod{primary}"),
            Self::Korean => format!("**{name}**: `{stereotype}` Pod{primary}"),
        }
    }

    pub fn provides(self, types: &str) -> String {
        match self {
            Self::English => format!("Provides: {types}"),
            Self::Korean => format!("제공하는 타입: {types}"),
        }
    }

    /// The sentence ends with a colon when a list of the places follows it.
    pub fn injected_into_places(self, count: usize) -> String {
        let end = if count == 0 { "." } else { ":" };
        match self {
            Self::English => format!("Injected into {}{end}", counted(count, "place")),
            Self::Korean => format!("{count}곳에 주입됩니다{end}"),
        }
    }

    pub fn mark_primary(self, name: &str) -> String {
        match self {
            Self::English => format!("Mark {name} as @Primary"),
            Self::Korean => format!("{name}에 @Primary 붙이기"),
        }
    }

    // Lenses of the event flow.

    pub fn show_event_flow(self) -> String {
        match self {
            Self::English => "Show event flow".to_owned(),
            Self::Korean => "이벤트 흐름 보기".to_owned(),
        }
    }

    pub fn emitted_at(self, count: usize) -> String {
        match self {
            Self::English => format!("emitted at {}", counted(count, "place")),
            Self::Korean => format!("발행 {count}곳"),
        }
    }

    pub fn received_by(self, count: usize) -> String {
        match self {
            Self::English => format!("received by {}", counted(count, "handler")),
            Self::Korean => format!("핸들러 {count}개가 받음"),
        }
    }

    pub fn undone_by(self, count: usize) -> String {
        match self {
            Self::English => format!(
                "if this fails: {} {} earlier steps",
                counted(count, "handler"),
                if count == 1 { "undoes" } else { "undo" }
            ),
            Self::Korean => format!("실패하면: 핸들러 {count}개가 앞 단계를 되돌림"),
        }
    }

    // Diagnostics of the event flow.

    pub fn emits_here(self, node: &str, event: &str) -> String {
        match self {
            Self::English => format!("{node} emits {event} here"),
            Self::Korean => format!("여기서 {node}: {event} 발행"),
        }
    }

    pub fn event_cycle(self, chain: &str, emitted: &str, back_to: &str) -> String {
        match self {
            Self::English => format!(
                "Event cycle: {chain}. This call emits {emitted}, which leads back to {back_to}."
            ),
            Self::Korean => format!(
                "이벤트 순환: {chain}. 이 호출이 발행하는 {emitted} 이벤트가 다시 {back_to} 이벤트로 이어집니다."
            ),
        }
    }

    pub fn unreadable_emission(self) -> String {
        match self {
            Self::English => {
                "The event type of this publish call cannot be read from the code.".to_owned()
            }
            Self::Korean => "이 발행 호출의 이벤트 타입을 코드에서 읽을 수 없습니다.".to_owned(),
        }
    }

    pub fn no_receiver(self, event: &str) -> String {
        match self {
            Self::English => format!("No handler in this workspace receives {event}."),
            Self::Korean => format!("이 워크스페이스에 {event} 이벤트를 받는 핸들러가 없습니다."),
        }
    }

    pub fn no_fault_handler(self, event: &str) -> String {
        match self {
            Self::English => {
                format!("No @on_fault handler undoes {event} when its receiver fails.")
            }
            Self::Korean => format!(
                "{event} 이벤트를 받은 핸들러가 실패했을 때 되돌릴 @on_fault 핸들러가 없습니다."
            ),
        }
    }
}
