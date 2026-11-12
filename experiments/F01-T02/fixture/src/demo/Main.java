package demo;
import java.util.List;
import lib.Picker;
public final class Main {
    private static String shadow = "alan";
    public static String run() {
        String value = "İstanbul"; // Unicode ve boşluk korunmalı
        { String shadow = "yerel"; if (shadow.isEmpty() || Main.shadow.isEmpty()) throw new IllegalStateException(); }
        return Picker.choose(Helper.first(List.of(value))) + "/" + Picker.choose(7);
    }
    public static void main(String[] args) { System.out.println(run()); }
}
