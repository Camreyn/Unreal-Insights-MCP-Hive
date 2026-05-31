#include "MCPHiveTraceHostEditor.h"
#include "Modules/ModuleManager.h"

class FMCPHiveTraceHostEditorModule final : public IModuleInterface
{
};

IMPLEMENT_MODULE(FMCPHiveTraceHostEditorModule, MCPHiveTraceHostEditor);
