# spakky-saga

> `spakky-saga`는 구독자가 포기한 이벤트의 `Fault`를 발행하고, `@on_fault` 핸들러로 받아 되돌리는 코리오그래피 사가 패키지입니다.

이벤트 Fault — `Fault`, `on_fault`, 원인 사슬, Fault를 발행하는 delivery listener

## 플러그인 진입점

::: spakky.saga.main
    options:
      show_root_heading: false

## Fault

::: spakky.saga.fault
    options:
      show_root_heading: false

## Fault 핸들러

::: spakky.saga.routing
    options:
      show_root_heading: false

## 원인 사슬

::: spakky.saga.causation
    options:
      show_root_heading: false

## 알려진 이벤트 타입

::: spakky.saga.known_events
    options:
      show_root_heading: false

## Delivery Listener

::: spakky.saga.listener
    options:
      show_root_heading: false

## 에러

::: spakky.saga.error
    options:
      show_root_heading: false
