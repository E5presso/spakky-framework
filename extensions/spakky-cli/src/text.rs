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

    pub fn injects_by_application(self, chosen: &str, requested: &str) -> String {
        match self {
            Self::English => {
                format!("Each application injects its own pod of {requested}: {chosen}.")
            }
            Self::Korean => {
                format!("애플리케이션마다 자기 {requested} Pod를 주입합니다: {chosen}.")
            }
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

    // Live part of a hover: what the application the editor started reports.

    pub fn live_heading(self) -> &'static str {
        match self {
            Self::English => "**Running application**",
            Self::Korean => "**실행 중인 앱**",
        }
    }

    /// `milliseconds` is already formatted.
    pub fn live_created(self, milliseconds: &str, count: u64) -> String {
        match (self, count) {
            (Self::English, 1) => format!("Created in {milliseconds} ms."),
            (Self::English, _) => {
                format!("Created {count} times; the last one took {milliseconds} ms.")
            }
            (Self::Korean, 1) => format!("만드는 데 {milliseconds} ms 걸렸습니다."),
            (Self::Korean, _) => {
                format!("{count}번 만들어졌고, 마지막에 {milliseconds} ms 걸렸습니다.")
            }
        }
    }

    pub fn live_not_created(self) -> String {
        match self {
            Self::English => "Not created yet: it is lazy, or nothing has asked for it.".to_owned(),
            Self::Korean => {
                "아직 만들어지지 않았습니다. Lazy이거나 아직 아무도 요청하지 않았습니다.".to_owned()
            }
        }
    }

    pub fn live_received(self) -> &'static str {
        match self {
            Self::English => "Injected:",
            Self::Korean => "주입된 Pod:",
        }
    }

    pub fn live_nothing(self) -> &'static str {
        match self {
            Self::English => "nothing",
            Self::Korean => "없음",
        }
    }

    /// `pods` is already Markdown.
    pub fn live_parameter_received(self, pods: &str) -> String {
        match self {
            Self::English => format!("The running application injected {pods} here."),
            Self::Korean => format!("실행 중인 앱이 여기에 주입한 Pod: {pods}."),
        }
    }

    pub fn live_parameter_received_nothing(self) -> String {
        match self {
            Self::English => {
                "The running application injected nothing here: no pod provides this optional parameter."
                    .to_owned()
            }
            Self::Korean => {
                "실행 중인 앱은 여기에 아무것도 주입하지 않았습니다. 이 선택 인자를 제공하는 Pod가 없습니다."
                    .to_owned()
            }
        }
    }

    pub fn live_owner_not_created(self, owner: &str) -> String {
        match self {
            Self::English => format!("The running application has not created {owner} yet."),
            Self::Korean => format!("실행 중인 앱은 아직 {owner} Pod를 만들지 않았습니다."),
        }
    }

    pub fn live_pod_missing(self, name: &str) -> String {
        match self {
            Self::English => format!(
                "The running application has no pod declared by {name}. Restart it if you changed this file after it started."
            ),
            Self::Korean => format!(
                "실행 중인 앱에는 {name} 선언으로 만든 Pod가 없습니다. 앱을 시작한 뒤 이 파일을 고쳤다면 앱을 다시 시작하세요."
            ),
        }
    }

    pub fn live_parameter_missing(self, parameter: &str) -> String {
        match self {
            Self::English => format!(
                "The running application's pod has no parameter `{parameter}`. Restart it if you changed this file after it started."
            ),
            Self::Korean => format!(
                "실행 중인 앱의 Pod에는 `{parameter}` 인자가 없습니다. 앱을 시작한 뒤 이 파일을 고쳤다면 앱을 다시 시작하세요."
            ),
        }
    }

    // Hover on a route handler.

    /// `handler` is already Markdown.
    pub fn route_heading(self, method: &str, path: &str, handler: &str) -> String {
        match self {
            Self::English => format!("**{method}** `{path}`: route handled by {handler}"),
            Self::Korean => format!("**{method}** `{path}`: 핸들러 {handler}의 라우트"),
        }
    }

    pub fn route_unresolved(self) -> &'static str {
        match self {
            Self::English => {
                "A part of the path or the method is not a literal in the source; it reads `<dynamic>`."
            }
            Self::Korean => {
                "경로나 메서드의 일부가 소스에서 리터럴이 아니라서 `<dynamic>`으로 표시합니다."
            }
        }
    }

    pub fn live_served_at(self, methods: &str, path: &str) -> String {
        match self {
            Self::English => format!("Served at {methods} `{path}`."),
            Self::Korean => format!("{methods} `{path}`로 등록되어 있습니다."),
        }
    }

    /// `average` and `max` are already formatted milliseconds.
    pub fn live_metrics(
        self,
        method: &str,
        requests: u64,
        errors: u64,
        average: &str,
        max: &str,
    ) -> String {
        match self {
            Self::English => format!(
                "{method}: {}, {} (5xx), average {average} ms, max {max} ms",
                counted(requests as usize, "request"),
                counted(errors as usize, "server error"),
            ),
            Self::Korean => format!(
                "{method}: 요청 {requests}건, 서버 오류(5xx) {errors}건, 평균 {average} ms, 최대 {max} ms"
            ),
        }
    }

    pub fn live_no_requests(self, method: &str) -> String {
        match self {
            Self::English => format!("{method}: no requests yet"),
            Self::Korean => format!("{method}: 아직 요청 없음"),
        }
    }

    pub fn live_route_missing(self) -> String {
        match self {
            Self::English => "The running application does not serve this handler. Restart it if you changed this file after it started.".to_owned(),
            Self::Korean => "실행 중인 앱에는 이 핸들러로 등록된 라우트가 없습니다. 앱을 시작한 뒤 이 파일을 고쳤다면 앱을 다시 시작하세요.".to_owned(),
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
