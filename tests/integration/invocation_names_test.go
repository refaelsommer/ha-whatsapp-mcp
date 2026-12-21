package wa

import "testing"

func TestInvocationNames(t *testing.T) {
	t.Setenv("HA_DOT_INVOCATION_NAMES", " רובי , ,RoBot,דוט שלי,a.b")
	for _, text := range []string{"רובי", "רובי, מה השעה?", "שלום רובי!", "(רובי)", "👋רובי🙂", "מרובים ואז רובי,", "ROBOT?", "דוט שלי:", "a.b", "שלום\nרובי"} {
		if !isAssistantInvocation(text) {
			t.Errorf("missed standalone name in %q", text)
		}
	}
	for _, text := range []string{"", "מרובים", "מרובי", "רובים", "רובי2", "xרובי", "רובי_א", "רובי\u05b4ם", "robotics", "myRobot", "דוט שליח", "axb", "סתם"} {
		if isAssistantInvocation(text) {
			t.Errorf("unexpected invocation in %q", text)
		}
	}
}
