#include <iostream>
#include <stack>
#include <string>

using namespace std;

bool is_balanced(const string& expression) {
    stack<char> stack;
    const string opening_brackets = "({[";
    const string closing_brackets = ")}]";
    const string::size_type n = expression.size();

    for (size_t i = 0; i < n; ++i) {
        char current_char = expression[i];
        if (opening_brackets.find(current_char) != string::npos) {
            stack.push(current_char);
        } else if (closing_brackets.find(current_char) != string::npos) {
            if (stack.empty()) {
                return false;
            }
            char top_char = stack.top();
            stack.pop();
            if ((current_char == ')' && top_char != '(') ||
                (current_char == '}' && top_char != '{') ||
                (current_char == ']' && top_char != '[')) {
                return false;
            }
        }
    }

    return stack.empty();
}

int main() {
    string expressions[] = {"{[()]}", "{[(])}", "{{[[(())]]}}", "({[]})"};

    for (const string& exp : expressions) {
        if (is_balanced(exp)) {
            cout << "The expression '" << exp << "' is balanced." << endl;
        } else {
            cout << "The expression '" << exp << "' is not balanced." << endl;
        }
    }

    return 0;
}
